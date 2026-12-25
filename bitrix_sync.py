"""
Лёгкий ОДНОНАПРАВЛЕННЫЙ (по стадии — только Bitrix -> мы) мост синхронизации с
Bitrix24 — решение пользователя 2026-08-05 вместо полного переезда (не требует
публичного хостинга/OAuth-плейсмента, работает через входящий вебхук).

Направление Bitrix -> мы: опрос сделок в заданной стадии («Просчёт»), автосоздание
локальных заказов/клиентов (сопоставление по id, не по имени — не плодит дубли).
Направление мы -> Bitrix: явная кнопка "Отправить в Bitrix" толкает сумму текущего
КП + все сгенерированные документы заказа в таймлайн привязанной сделки.

Стадии заказа НЕ толкаются обратно в Bitrix (осознанное решение пользователя —
Bitrix остаётся первоисточником по стадии, без двусторонних конфликтов).

См. план (при следующем обращении к этой теме) и память
project_bitrix_sync_bridge_2026_08_05 за детали/подводные камни.
"""

import base64
import os
from datetime import datetime, timedelta

import requests
from requests.adapters import HTTPAdapter

import database as db

AUTO_SYNC_THROTTLE_MINUTES = 3
REQUEST_TIMEOUT_SECONDS = 35

_session = requests.Session()
_adapter = HTTPAdapter(max_retries=2, pool_connections=5, pool_maxsize=5)
_session.mount("https://", _adapter)
_session.mount("http://", _adapter)


def _safe_ascii_filename(filename, fallback_prefix="order_file"):
    """Преобразует имя файла в безопасный латинский ASCII-вид для Bitrix24 REST API
    (Битрикс24 Диск зависает/вызывает таймаут при передаче кириллицы в параметре FILES crm.timeline.comment.add)."""
    translit_map = {
        'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e',
        'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
        'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
        'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch',
        'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
    }
    base, ext = os.path.splitext(filename)
    res = []
    for ch in base:
        low = ch.lower()
        if low in translit_map:
            res.append(translit_map[low].upper() if ch.isupper() else translit_map[low])
        elif ch.isalnum() or ch in ('_', '-'):
            res.append(ch)
        else:
            res.append('_')
    safe_name = ''.join(res).strip('_')
    if not safe_name:
        safe_name = fallback_prefix
    return f"{safe_name}{ext}"


class BitrixSyncError(Exception):
    """Ошибка обращения к Bitrix24 REST (сеть/лимит/невалидный ответ/не настроено) —
    вызывающий UI-код должен показать текст пользователю, не проглатывать молча."""


def _webhook_url():
    url = os.environ.get('BITRIX_WEBHOOK_URL') or db.get_integration_setting('bitrix_webhook_url')
    if not url:
        raise BitrixSyncError("Вебхук Bitrix24 не настроен — заполните в .env или Справочнике → Bitrix24.")
    return url.rstrip('/')


def _call(method, params=None):
    """Один вызов метода Bitrix24 REST через входящий вебхук (POST, JSON-тело)."""
    url = f"{_webhook_url()}/{method}.json"
    try:
        resp = _session.post(url, json=params or {}, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.RequestException as e:
        raise BitrixSyncError(f"Не удалось связаться с Bitrix24: {e}")
    if resp.status_code == 503:
        raise BitrixSyncError("Bitrix24 вернул 503 (превышен лимит запросов) — попробуйте чуть позже.")
    try:
        data = resp.json()
    except ValueError:
        raise BitrixSyncError(f"Bitrix24 вернул не-JSON ответ (HTTP {resp.status_code}).")
    if 'error' in data:
        raise BitrixSyncError(f"Bitrix24: {data.get('error_description') or data['error']}")
    return data.get('result')


def test_connection():
    """Простая проверка вебхука (метод profile — данные текущего пользователя-
    создателя вебхука) — для кнопки «Проверить соединение» в настройках."""
    result = _call('profile')
    return result or {}


def fetch_deals_in_stage(stage_id):
    """Список сделок в указанной стадии (STAGE_ID) целиком — без инкрементального
    фильтра по дате изменения (crm.deal.list не подтверждённо поддерживает
    DATE_MODIFY в документации — берём весь список стадии и сверяем с уже
    привязанными локально; надёжнее для небольшого портала, дороже по трафику)."""
    result = _call('crm.deal.list', {
        'filter': {'STAGE_ID': stage_id},
        'select': ['ID', 'TITLE', 'COMPANY_ID', 'OPPORTUNITY'],
    })
    return result or []


def fetch_recent_deals(limit=20):
    """Последние изменённые сделки СО ВСЕХ стадий/воронок, без фильтра по стадии —
    чисто диагностический вызов (кнопка «Показать последние сделки» в настройках),
    чтобы найти точный STAGE_ID реальной сделки вместо угадывания/копирования
    вручную из JSON. CATEGORY_ID показывает номер воронки — у сделок из НЕ
    дефолтной воронки STAGE_ID идёт с префиксом C{CATEGORY_ID}:..."""
    result = _call('crm.deal.list', {
        'order': {'DATE_MODIFY': 'DESC'},
        'select': ['ID', 'TITLE', 'STAGE_ID', 'CATEGORY_ID', 'COMPANY_ID', 'DATE_MODIFY'],
    })
    return (result or [])[:limit]


def _get_or_create_local_client(company_id, user_id=None):
    """Находит локального клиента по bitrix_company_id, иначе создаёт новый из
    crm.company.get — сопоставление по ID, НЕ по имени (риск ложных совпадений)."""
    if not company_id:
        return None
    existing = db.get_client_by_bitrix_id(company_id)
    if existing:
        return existing['id']
    company = _call('crm.company.get', {'id': company_id}) or {}
    name = company.get('TITLE') or f"Компания Bitrix #{company_id}"
    phone_list = company.get('PHONE') or []
    email_list = company.get('EMAIL') or []
    phone = phone_list[0].get('VALUE', '') if phone_list else ''
    email = email_list[0].get('VALUE', '') if email_list else ''
    return db.create_client(name=name, phone=phone, email=email, bitrix_company_id=str(company_id))


def sync_new_orders_from_bitrix(user_id=None):
    """Опрашивает Bitrix24 на предмет сделок в стадии «Просчёт» и создаёт локальные
    заказы для тех, что ещё не привязаны (bitrix_deal_id). Возвращает диагностический
    словарь {'created': [{'order_id','title'}, ...], 'found_total': N,
    'already_linked': N, 'skipped_no_company': N, 'details': [{'deal_id','title',
    'outcome'}, ...]} — раньше возвращался просто список `created`, но «0 создано»
    само по себе неотличимо от «сделок в стадии вообще нет» (найдены реальные случаи
    2026-08-05: STAGE_ID был верный, `crm.deal.list` реально находил сделки, но все
    они тихо пропускались из-за отсутствия COMPANY_ID — пользователю это выглядело
    как «сделок не найдено»). `details` даёт разбор ПО КАЖДОЙ сделке (какая уже
    привязана, какая пропущена и почему) — агрегатных счётчиков оказалось
    недостаточно, тот же день выяснилось, что пользователю нужно видеть, какая
    ИМЕННО из 5 сделок в какую категорию попала, а не только сколько их. Бросает
    BitrixSyncError при сбое/отсутствии настройки — вызывающий код (UI) решает,
    как это показать."""
    stage_id = db.get_integration_setting('bitrix_stage_id_proschet')
    if not stage_id:
        raise BitrixSyncError("STAGE_ID стадии «Просчёт» не настроен — заполните в Справочнике → Bitrix24.")

    deals = fetch_deals_in_stage(stage_id)
    created = []
    already_linked = 0
    skipped_no_company = 0
    details = []
    for deal in deals:
        deal_id = deal.get('ID')
        title = deal.get('TITLE') or (f"Сделка Bitrix #{deal_id}" if deal_id else "Сделка без ID")
        if not deal_id:
            continue
        if db.get_order_by_bitrix_deal_id(deal_id):
            already_linked += 1
            details.append({'deal_id': deal_id, 'title': title, 'outcome': 'already_linked'})
            continue  # уже есть локальный заказ на эту сделку
        client_id = _get_or_create_local_client(deal.get('COMPANY_ID'), user_id)
        if client_id is None:
            skipped_no_company += 1
            details.append({'deal_id': deal_id, 'title': title, 'outcome': 'skipped_no_company'})
            continue  # сделка без компании — заказ без клиента создать нельзя (NOT NULL)
        order_id = db.create_order(client_id, title, user_id=user_id, bitrix_deal_id=str(deal_id))
        created.append({'order_id': order_id, 'title': title})
        details.append({'deal_id': deal_id, 'title': title, 'outcome': 'created'})
    return {'created': created, 'found_total': len(deals),
            'already_linked': already_linked, 'skipped_no_company': skipped_no_company,
            'details': details}


def maybe_auto_sync(user_id=None):
    """Throttled автопроверка — вызывается на каждый рендер доски заказов, но
    реально стучится в Bitrix не чаще, чем раз в AUTO_SYNC_THROTTLE_MINUTES минут.
    Таймер хранится в БД (не в st.session_state), иначе у каждой вкладки/менеджера
    был бы свой независимый отсчёт. Тихо возвращает None, если интеграция ещё не
    настроена, идёт троттлинг, или запрос не удался (ошибку молча не копим — просто
    не обновляем таймер, следующая попытка не будет ждать полный интервал зря;
    явную ошибку показывает только ручная кнопка «Обновить из Bitrix»,
    см. force_sync_now())."""
    if not db.get_integration_setting('bitrix_webhook_url') or not db.get_integration_setting('bitrix_stage_id_proschet'):
        return None
    last_sync_raw = db.get_integration_setting('bitrix_last_sync_at')
    if last_sync_raw:
        try:
            last_sync = datetime.fromisoformat(last_sync_raw)
            if datetime.now() - last_sync < timedelta(minutes=AUTO_SYNC_THROTTLE_MINUTES):
                return None
        except ValueError:
            pass
    try:
        sync_result = sync_new_orders_from_bitrix(user_id)
    except BitrixSyncError:
        return None
    db.set_integration_setting('bitrix_last_sync_at', datetime.now().isoformat(), user_id)
    return sync_result


def force_sync_now(user_id=None):
    """Принудительная проверка по кнопке «🔄 Обновить из Bitrix» — игнорирует
    троттлинг, пробрасывает BitrixSyncError наружу (UI должен показать её явно,
    в отличие от тихой автопроверки). Возвращает диагностический словарь — см.
    sync_new_orders_from_bitrix()."""
    sync_result = sync_new_orders_from_bitrix(user_id)
    db.set_integration_setting('bitrix_last_sync_at', datetime.now().isoformat(), user_id)
    return sync_result


def push_order_to_bitrix(order_id, user_id=None):
    """Толкает сумму текущего КП заказа (OPPORTUNITY) и все сгенерированные
    документы заказа (комментарием с файлами в таймлайн) в привязанную сделку.
    Бросает BitrixSyncError при отсутствии привязки/сбое сети."""
    order = db.get_order(order_id)
    if not order:
        raise BitrixSyncError("Заказ не найден.")
    deal_id = order.get('bitrix_deal_id')
    if not deal_id:
        raise BitrixSyncError("Этот заказ не привязан к сделке Bitrix24.")

    order_kps = db.get_order_kps(order_id)
    total_sum = order_kps[0]['total_amount'] if order_kps else None
    if total_sum is not None:
        _call('crm.deal.update', {'id': deal_id, 'fields': {'OPPORTUNITY': total_sum}})

    documents = db.get_order_documents(order_id)
    files = []
    for doc in documents:
        path = doc.get('file_path')
        if not path or not os.path.exists(path):
            continue
        with open(path, 'rb') as f:
            content_b64 = base64.b64encode(f.read()).decode('ascii')
        files.append([_safe_ascii_filename(os.path.basename(path)), content_b64])

    if files:
        _call('crm.timeline.comment.add', {
            'fields': {
                'ENTITY_ID': deal_id, 'ENTITY_TYPE': 'deal',
                'COMMENT': 'Документы из калькулятора', 'FILES': files,
            },
        })
    return {'sum_pushed': total_sum, 'files_count': len(files)}


def delete_deal(deal_id):
    """Удаляет сделку в Bitrix24 (crm.deal.delete).

    Действие необратимо — вызывается только по явному подтверждению пользователя
    (в карточке заказа: «🗑 Удалить сделку в Bitrix» → «✅ Да, удалить сделку»)."""
    if not deal_id:
        raise BitrixSyncError("Не указан номер сделки Bitrix24.")
    _call('crm.deal.delete', {'id': deal_id})
    return True


def delete_spa_item(item_id, entity_type_id=None):
    """Удаляет элемент смарт-процесса Bitrix24 (crm.item.delete) — например,
    карточку заказа стеклопакетов. entity_type_id — id типа смарт-процесса; если
    не передан, берётся из настройки bitrix_steklo_spa_entity_type_id."""
    if not item_id:
        raise BitrixSyncError("Не указан элемент смарт-процесса Bitrix24.")
    params = {'id': item_id}
    if not entity_type_id:
        entity_type_id = db.get_integration_setting('bitrix_steklo_spa_entity_type_id')
    if entity_type_id:
        params['entityTypeId'] = entity_type_id
    _call('crm.item.delete', params)
    return True



def notify_new_steklo_sales_order(order_no, items_count, area_total_m2, author_name=None):
    """Сообщение в Bitrix24 о новом заказе стеклопакетов от продажника (страница
    «Заказ стеклопакетов» -> очередь на импорт в производство, см.
    steklo_sales_order_page в app.py). Получатель — ID пользователя Bitrix24 из
    настройки 'bitrix_notify_user_id' (заполняется в Справочнике -> Bitrix24, тот
    же экран, что и вебхук).

    im.message.add (личный диалог с DIALOG_ID = ID пользователя), а НЕ
    im.notify.personal.add — вторая версия была первой реализацией 2026-09-14,
    но пользователь проверил вживую: сообщение приходило ТОЛЬКО в ленту
    «Уведомления» (колокольчик), не в Мессенджер/чаты, что не устраивало
    («желательно, чтобы улетало уведомление в чат»). im.message.add кладёт
    настоящее сообщение в личный чат (от имени владельца вебхука) — видно в
    Мессенджере как обычная переписка. Тоже требует расширенных прав вебхука
    (модуль «Мессенджер (im)») — исправлено пользователем 2026-09-14 (расширил
    вебхук после ошибки "requires higher privileges").

    Не критично для сохранения заказа: вызывающий код должен ловить
    BitrixSyncError и не блокировать сохранение при сбое."""
    user_id = db.get_integration_setting('bitrix_notify_user_id')
    if not user_id:
        raise BitrixSyncError(
            "Не задан получатель уведомлений о заказах стеклопакетов "
            "(ID пользователя Bitrix24) — заполните в Справочнике → Bitrix24.")
    who = f" ({author_name})" if author_name else ""
    text = (f"🪟 Новый заказ стеклопакетов №{order_no or '—'}{who}: "
            f"{items_count} поз., {area_total_m2:g} м². Ждёт импорта в «Калькулятор "
            f"стеклопакета» на производстве.")
    _call('im.message.add', {'DIALOG_ID': str(user_id), 'MESSAGE': text})


def push_steklo_sales_order_to_spa(order_no, items, note=None, author_name=None, file_path=None):
    """Создаёт элемент в смарт-процессе (CRM Smart Process/SPA) Bitrix24 по заказу
    стеклопакетов от продажника — параллельно с чат-уведомлением
    (notify_new_steklo_sales_order), решение пользователя 2026-09-14: и элемент
    в смарт-процесс, и сообщение в чат, один элемент = весь заказ (не по
    позиции). Смарт-процесс — id из настройки 'bitrix_steklo_spa_entity_type_id'
    (заполняется в Справочнике -> Bitrix24; это entityTypeId, видно в адресе
    страницы смарт-процесса вида /crm/type/<entityTypeId>/).

    Поля смарт-процесса — ПОЛЬЗОВАТЕЛЬСКИЕ (у каждого своя настройка), заранее
    неизвестны, поэтому НЕ хардкодим код поля под описание: сначала спрашиваем
    crm.item.fields, и если стандартное поле 'comments' у типа есть — кладём
    туда полный текст заказа (список позиций); если нет — состав заказа уйдёт
    только в title (коротко) и в чат (там весь список точно будет). 'title'
    есть у всех типов CRM item по определению.

    file_path (опц.) — «страховка от потери заказа» (решение пользователя
    2026-09-14): .json от steklo_order_generator.export_sales_order_json,
    точная копия позиций заказа для повторного импорта в «Калькулятор
    стеклопакета» (см. import_sales_order_json в app.py), если запись в
    очереди steklo_sales_orders в БД потеряется/испортится. Прикладывается
    ВСЕГДА комментарием в таймлайн элемента (не в поле 'comments' — оно
    текстовое, вложение не несёт) через ENTITY_TYPE_ID (числовой, для
    динамических CRM-сущностей, в отличие от текстового ENTITY_TYPE
    'deal'/'lead'/... у push_order_to_bitrix) + FILES (тот же приём, что и
    там — [[имя, base64]]).

    Возвращает dict {'item_id', 'file_attached' (bool), 'file_error' (str|None)}.
    Не критично для сохранения заказа: вызывающий код должен ловить
    BitrixSyncError и не блокировать сохранение при сбое."""
    entity_type_id = db.get_integration_setting('bitrix_steklo_spa_entity_type_id')
    if not entity_type_id:
        raise BitrixSyncError(
            "Не задан ID смарт-процесса Bitrix24 для заказов стеклопакетов "
            "(entityTypeId) — заполните в Справочнике → Bitrix24.")
    try:
        entity_type_id = int(entity_type_id)
    except ValueError:
        raise BitrixSyncError(
            f"ID смарт-процесса «{entity_type_id}» — не число (нужен entityTypeId, "
            "видно в адресе страницы смарт-процесса: /crm/type/ЧИСЛО/).")

    lines = []
    total_area = 0.0
    for it in items:
        h, w, qty = it.get("height_mm", 0), it.get("width_mm", 0), it.get("qty", 0)
        area = round(h / 1000 * w / 1000 * qty, 2)
        total_area += area
        mark = " ⚠️нестанд." if it.get("nonstd") else ""
        lines.append(f"{it.get('filling', '?')}{mark} — {h}×{w} мм × {qty} шт = {area} м²")
    who = f"\nАвтор: {author_name}" if author_name else ""
    note_txt = f"\nКомментарий: {note}" if note else ""
    body = (f"Заказ стеклопакетов №{order_no or '—'}\n"
            + "\n".join(lines)
            + f"\nИтого: {len(items)} поз., {round(total_area, 2)} м²{who}{note_txt}")

    fields_info = _call('crm.item.fields', {'entityTypeId': entity_type_id}) or {}
    available_fields = set((fields_info or {}).get('fields', {}).keys())
    fields = {'title': f"Заказ стеклопакетов №{order_no or '—'}"}
    if 'comments' in available_fields:
        fields['comments'] = body
    if 'sourceDescription' in available_fields:
        fields['sourceDescription'] = body

    result = _call('crm.item.add', {'entityTypeId': entity_type_id, 'fields': fields}) or {}
    item = result.get('item') or {}
    item_id = item.get('id')

    # Заполняем вкладку «Товары» (productRows) в смарт-процессе Bitrix24
    if item_id and items:
        product_rows = []
        for it in items:
            h, w, qty = it.get("height_mm", 0), it.get("width_mm", 0), it.get("qty", 0)
            mark = " (нестанд.)" if it.get("nonstd") else ""
            p_name = f"{it.get('filling', 'Стеклопакет')}{mark} ({h}×{w} мм)"
            product_rows.append({
                'productName': p_name,
                'quantity': qty or 1,
                'measureCode': 796,  # шт
            })
        owner_type = f"T{hex(entity_type_id)[2:]}"
        try:
            _call('crm.item.productrow.set', {
                'ownerType': owner_type,
                'ownerId': item_id,
                'productRows': product_rows,
            })
        except BitrixSyncError:
            pass

    file_attached = False
    file_error = None
    if item_id:
        comment_text = (
            f"{body}\n\n"
            f"Файл заказа №{order_no or '—'} для восстановления (см. вложение) — если "
            "заказ пропадёт из очереди на импорт, загрузите его на странице «Калькулятор "
            "стеклопакета» → «Восстановить заказ из файла»."
        )
        timeline_fields = {
            'ENTITY_ID': item_id,
            'ENTITY_TYPE_ID': entity_type_id,
            'ENTITY_TYPE': f"DYNAMIC_{entity_type_id}",
            'COMMENT': comment_text
        }
        if file_path and os.path.exists(file_path):
            try:
                with open(file_path, 'rb') as f:
                    content_b64 = base64.b64encode(f.read()).decode('ascii')
                safe_fname = _safe_ascii_filename(os.path.basename(file_path), fallback_prefix=f"order_{order_no or 'steklo'}")
                timeline_fields['FILES'] = [[safe_fname, content_b64]]
            except OSError as e:
                file_error = f"Не удалось прочитать файл для вложения: {e}"
        try:
            _call('crm.timeline.comment.add', {'fields': timeline_fields})
            file_attached = 'FILES' in timeline_fields
        except BitrixSyncError as e:
            # Сбой комментария/вложения не критичен — элемент уже создан.
            file_error = file_error or str(e)
    return {'item_id': item_id, 'file_attached': file_attached, 'file_error': file_error}


STEKLO_PROD_TO_B24_STAGE = {
    'queued': 'DT1038_14:NEW',
    'in_calc': 'DT1038_14:UC_T1OK9L',
    'cutting': 'DT1038_14:UC_OPCENA',
    'assembly': 'DT1038_14:PREPARATION',
    'ready': 'DT1038_14:CLIENT',
    'shipped': 'DT1038_14:UC_ZL8FF5',
}

B24_STAGE_TO_STEKLO_PROD = {
    'DT1038_14:NEW': 'queued',
    'DT1038_14:UC_T1OK9L': 'in_calc',
    'DT1038_14:UC_OPCENA': 'cutting',
    'DT1038_14:PREPARATION': 'assembly',
    'DT1038_14:CLIENT': 'ready',
    'DT1038_14:UC_ZL8FF5': 'shipped',
    'DT1038_14:SUCCESS': 'shipped',
}


def notify_steklo_prod_status(order_no, prod_status_label, spa_item_id=None, author_name=None, prod_status_code=None):
    """Перемещает карточку смарт-процесса Bitrix24 на соответствующую стадию и
    отправляет обновление производственного статуса в таймлайн и чат Bitrix24."""
    who = f" ({author_name})" if author_name else ""
    text = f"🏭 Заказ стеклопакетов №{order_no or '—'}{who}: статус запуска → «{prod_status_label}»."

    stage_updated = False
    spa_commented = False
    chat_sent = False
    errors = []

    entity_type_id = db.get_integration_setting('bitrix_steklo_spa_entity_type_id')
    if spa_item_id and entity_type_id:
        try:
            et_id = int(entity_type_id)
            target_stage = STEKLO_PROD_TO_B24_STAGE.get(prod_status_code or '')
            if target_stage:
                _call('crm.item.update', {
                    'entityTypeId': et_id,
                    'id': int(spa_item_id),
                    'fields': {'stageId': target_stage},
                })
                stage_updated = True
            _call('crm.timeline.comment.add', {
                'fields': {
                    'ENTITY_ID': int(spa_item_id),
                    'ENTITY_TYPE_ID': et_id,
                    'ENTITY_TYPE': f"DYNAMIC_{et_id}",
                    'COMMENT': text,
                }
            })
            spa_commented = True
        except Exception as e:
            errors.append(f"SPA: {e}")

    user_id = db.get_integration_setting('bitrix_notify_user_id')
    if user_id:
        try:
            _call('im.message.add', {'DIALOG_ID': str(user_id), 'MESSAGE': text})
            chat_sent = True
        except Exception as e:
            errors.append(f"Чат: {e}")

    return {'stage_updated': stage_updated, 'spa_commented': spa_commented, 'chat_sent': chat_sent, 'errors': errors}


def sync_steklo_statuses_from_bitrix(user_id=1):
    """Синхронизирует статусы запусков заказов стеклопакетов из смарт-процесса Bitrix24 (SPA)."""
    entity_type_id = db.get_integration_setting('bitrix_steklo_spa_entity_type_id')
    if not entity_type_id:
        raise BitrixSyncError("Не задан ID смарт-процесса Bitrix24 (bitrix_steklo_spa_entity_type_id)")
    et_id = int(entity_type_id)
    res = _call('crm.item.list', {
        'entityTypeId': et_id,
        'select': ['id', 'title', 'stageId'],
        'order': {'id': 'DESC'},
    })
    items = (res or {}).get('items') or []
    by_id = {str(it.get('id')): it for it in items if it.get('id') is not None}

    local_orders = db.get_recent_steklo_sales_orders(limit=200)
    updated = 0
    linked = 0
    for ord_row in local_orders:
        oid = ord_row['id']
        spa_id = str(ord_row.get('bitrix_spa_item_id') or '').strip()
        b_item = by_id.get(spa_id) if spa_id else None
        if not b_item:
            ono = (ord_row.get('order_no') or '').strip()
            if ono:
                for it in items:
                    title = str(it.get('title') or '')
                    if f"№{ono}" in title or f" {ono}" in title or title.strip() == ono:
                        b_item = it
                        break
                if b_item and b_item.get('id'):
                    db.set_steklo_sales_order_bitrix_id(oid, b_item['id'])
                    linked += 1
        if not b_item:
            continue
        stage_id = b_item.get('stageId') or ''
        mapped_status = B24_STAGE_TO_STEKLO_PROD.get(stage_id)
        if not mapped_status:
            continue
        current_status = ord_row.get('prod_status') or ('in_calc' if ord_row.get('status') == 'imported' else 'queued')
        if mapped_status != current_status:
            if db.update_steklo_sales_order_prod_status(oid, mapped_status, user_id):
                updated += 1
    return {'ok': True, 'checked': len(local_orders), 'b24_items': len(items), 'updated': updated, 'linked': linked}
