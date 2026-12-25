import sqlite3
import hashlib
import json
import bcrypt
from datetime import datetime
from contextlib import contextmanager

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "ng_calc.db")
FIRE_COMPANY_CODE = 'fire_doors'
ENTRANCE_INTERIOR_COMPANY_CODE = 'entrance_interior'
UNASSIGNED_COMPANY_CODE = 'unassigned'
MIXED_COMPANY_CODE = 'mixed_review'
ENTRANCE_INTERIOR_CALC_KINDS = {
    'metal', 'interior', 'interior_trim', 'interior_construct',
    'interior_construct_shchitovaya',
}


def _legacy_calculation_owner(params_json):
    """Classify historical calculator payloads; pre-calc_kind rows were PP."""
    if not params_json:
        return FIRE_COMPANY_CODE
    try:
        payload = json.loads(params_json)
    except (TypeError, json.JSONDecodeError):
        return UNASSIGNED_COMPANY_CODE
    if not isinstance(payload, dict):
        return UNASSIGNED_COMPANY_CODE
    kind = payload.get('calc_kind')
    if kind in ENTRANCE_INTERIOR_CALC_KINDS:
        return ENTRANCE_INTERIOR_COMPANY_CODE
    if kind in (None, 'pp'):
        return FIRE_COMPANY_CODE
    return UNASSIGNED_COMPANY_CODE


def _reject_entrance_interior_payload(payload):
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (TypeError, json.JSONDecodeError):
            return
    if isinstance(payload, dict) and payload.get('calc_kind') in ENTRANCE_INTERIOR_CALC_KINDS:
        raise ValueError('Расчёты входных/межкомнатных дверей нельзя сохранять в контуре ПП')


def _collapse_company_codes(codes):
    codes = set(codes)
    if MIXED_COMPANY_CODE in codes or len(codes & {FIRE_COMPANY_CODE, ENTRANCE_INTERIOR_COMPANY_CODE}) > 1:
        return MIXED_COMPANY_CODE
    for code in (FIRE_COMPANY_CODE, ENTRANCE_INTERIOR_COMPANY_CODE):
        if code in codes:
            return code
    return UNASSIGNED_COMPANY_CODE


def _classify_legacy_company_rows(cursor):
    """Backfill mixed legacy calculator data without assigning it all to PP."""
    for table in ('calculations', 'kp_items', 'order_items'):
        rows = cursor.execute(f'SELECT id, params_json FROM {table}').fetchall()
        for row in rows:
            owner = _legacy_calculation_owner(row['params_json'])
            cursor.execute(f'UPDATE {table} SET company_code = ? WHERE id = ?', (owner, row['id']))

    proposal_rows = cursor.execute(
        'SELECT id, client_id, order_id FROM commercial_proposals'
    ).fetchall()
    for row in proposal_rows:
        item_owners = [r['company_code'] for r in cursor.execute(
            'SELECT company_code FROM kp_items WHERE kp_id = ?', (row['id'],)
        ).fetchall()]
        owner = _collapse_company_codes(item_owners)
        cursor.execute('UPDATE commercial_proposals SET company_code = ? WHERE id = ?', (owner, row['id']))

    order_rows = cursor.execute('SELECT id, client_id FROM orders').fetchall()
    for row in order_rows:
        owners = [r['company_code'] for r in cursor.execute(
            'SELECT company_code FROM order_items WHERE order_id = ?', (row['id'],)
        ).fetchall()]
        owners.extend(r['company_code'] for r in cursor.execute(
            'SELECT company_code FROM commercial_proposals WHERE order_id = ?', (row['id'],)
        ).fetchall())
        cursor.execute('UPDATE orders SET company_code = ? WHERE id = ?', (_collapse_company_codes(owners), row['id']))

    def classify_clients():
        rows = cursor.execute('SELECT id FROM clients').fetchall()
        for row in rows:
            owners = [r['company_code'] for r in cursor.execute(
                'SELECT company_code FROM commercial_proposals WHERE client_id = ?', (row['id'],)
            ).fetchall()]
            owners.extend(r['company_code'] for r in cursor.execute(
                'SELECT company_code FROM orders WHERE client_id = ?', (row['id'],)
            ).fetchall())
            cursor.execute('UPDATE clients SET company_code = ? WHERE id = ?', (_collapse_company_codes(owners), row['id']))

    classify_clients()
    # Empty historical drafts can inherit a company from an attached order or client.
    for row in proposal_rows:
        item_count = cursor.execute('SELECT COUNT(*) FROM kp_items WHERE kp_id = ?', (row['id'],)).fetchone()[0]
        if item_count:
            continue
        owners = []
        if row['order_id'] is not None:
            order = cursor.execute('SELECT company_code FROM orders WHERE id = ?', (row['order_id'],)).fetchone()
            if order:
                owners.append(order['company_code'])
        if row['client_id'] is not None:
            client = cursor.execute('SELECT company_code FROM clients WHERE id = ?', (row['client_id'],)).fetchone()
            if client:
                owners.append(client['company_code'])
        cursor.execute('UPDATE commercial_proposals SET company_code = ? WHERE id = ?', (_collapse_company_codes(owners), row['id']))

    # A proposal cannot inherit another company's order/client relationship.
    for row in proposal_rows:
        proposal = cursor.execute(
            'SELECT company_code FROM commercial_proposals WHERE id = ?', (row['id'],)
        ).fetchone()
        owners = [proposal['company_code']] if proposal else []
        if row['order_id'] is not None:
            order = cursor.execute('SELECT company_code FROM orders WHERE id = ?', (row['order_id'],)).fetchone()
            if order:
                owners.append(order['company_code'])
        if row['client_id'] is not None:
            client = cursor.execute('SELECT company_code FROM clients WHERE id = ?', (row['client_id'],)).fetchone()
            if client:
                owners.append(client['company_code'])
        cursor.execute('UPDATE commercial_proposals SET company_code = ? WHERE id = ?', (_collapse_company_codes(owners), row['id']))

    # Re-evaluate orders and clients after empty drafts inherit their links.
    for row in order_rows:
        owners = [r['company_code'] for r in cursor.execute(
            'SELECT company_code FROM order_items WHERE order_id = ?', (row['id'],)
        ).fetchall()]
        owners.extend(r['company_code'] for r in cursor.execute(
            'SELECT company_code FROM commercial_proposals WHERE order_id = ?', (row['id'],)
        ).fetchall())
        cursor.execute('UPDATE orders SET company_code = ? WHERE id = ?', (_collapse_company_codes(owners), row['id']))
    classify_clients()

    document_rows = cursor.execute('SELECT id, client_id, kp_id, doc_type FROM documents').fetchall()
    for row in document_rows:
        owners = []
        if row['kp_id'] is not None:
            kp = cursor.execute('SELECT company_code FROM commercial_proposals WHERE id = ?', (row['kp_id'],)).fetchone()
            if kp:
                owners.append(kp['company_code'])
        if row['client_id'] is not None:
            client = cursor.execute('SELECT company_code FROM clients WHERE id = ?', (row['client_id'],)).fetchone()
            if client:
                owners.append(client['company_code'])
        if not owners and row['doc_type'] == 'steklo_report':
            owners.append(FIRE_COMPANY_CODE)
        cursor.execute('UPDATE documents SET company_code = ? WHERE id = ?', (_collapse_company_codes(owners), row['id']))

    cursor.execute('''
        UPDATE order_stage_history SET company_code = COALESCE(
            (SELECT company_code FROM orders WHERE orders.id = order_stage_history.order_id),
            ?
        )
    ''', (UNASSIGNED_COMPANY_CODE,))
    # These tables belong only to the established PP workflow.
    for table in ('shield_numbers', 'steklo_sales_orders', 'integration_settings'):
        cursor.execute(f'UPDATE {table} SET company_code = ?', (FIRE_COMPANY_CODE,))

@contextmanager
def get_db_connection():
    """Контекстный менеджер для подключения к БД"""
    conn = sqlite3.connect(DB_NAME, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 30000;")
    try:
        yield conn
    finally:
        conn.close()


def get_company_data_review_summary():
    """Return aggregate quarantine counts without exposing business records."""
    tables = (
        'calculations', 'commercial_proposals', 'kp_items', 'clients',
        'documents', 'orders', 'order_stage_history', 'order_items',
        'shield_numbers', 'steklo_sales_orders', 'integration_settings',
        'metal_price_overrides', 'metal_price_history', 'custom_metal_hardware',
        'interior_price_overrides', 'interior_price_history',
        'entrance_calculations',
        'interior_catalog_overrides', 'interior_catalog_history',
        'shared_material_overrides', 'shared_material_history',
        'interior_recipe_overrides', 'custom_interior_hardware', 'label_overrides',
        'naryad_template_rows', 'naryad_template_bindings',
        'naryad_template_images', 'door_scheme_offsets',
    )
    summary = {}
    with get_db_connection() as conn:
        cursor = conn.cursor()
        for table in tables:
            counts = cursor.execute(
                f'''SELECT company_code, COUNT(*) AS count FROM {table}
                    WHERE company_code IN (?, ?) GROUP BY company_code''',
                (UNASSIGNED_COMPANY_CODE, MIXED_COMPANY_CODE),
            ).fetchall()
            summary[table] = {
                UNASSIGNED_COMPANY_CODE: 0,
                MIXED_COMPANY_CODE: 0,
            }
            for row in counts:
                summary[table][row['company_code']] = row['count']
    return {
        'quarantine': summary,
        'totals': {
            code: sum(table_counts[code] for table_counts in summary.values())
            for code in (UNASSIGNED_COMPANY_CODE, MIXED_COMPANY_CODE)
        },
    }


def _migrate_calculator_reference_ownership():
    """Assign legacy calculator price/catalog rows to their owning company."""
    owners = {
        'metal_price_overrides': ENTRANCE_INTERIOR_COMPANY_CODE,
        'metal_price_history': ENTRANCE_INTERIOR_COMPANY_CODE,
        'custom_metal_hardware': ENTRANCE_INTERIOR_COMPANY_CODE,
        'interior_price_overrides': ENTRANCE_INTERIOR_COMPANY_CODE,
        'interior_price_history': ENTRANCE_INTERIOR_COMPANY_CODE,
        'interior_catalog_overrides': ENTRANCE_INTERIOR_COMPANY_CODE,
        'interior_catalog_history': ENTRANCE_INTERIOR_COMPANY_CODE,
        'shared_material_overrides': ENTRANCE_INTERIOR_COMPANY_CODE,
        'shared_material_history': ENTRANCE_INTERIOR_COMPANY_CODE,
        'interior_recipe_overrides': ENTRANCE_INTERIOR_COMPANY_CODE,
        'custom_interior_hardware': ENTRANCE_INTERIOR_COMPANY_CODE,
    }
    with get_db_connection() as conn:
        cursor = conn.cursor()
        for table, company_code in owners.items():
            columns = {row['name'] for row in cursor.execute(f'PRAGMA table_info({table})').fetchall()}
            if not columns:
                continue
            if 'company_code' not in columns:
                cursor.execute(
                    f"ALTER TABLE {table} ADD COLUMN company_code TEXT NOT NULL DEFAULT '{company_code}'"
                )
            # These tables belong exclusively to the named calculator. Normalize
            # all legacy/default-tagged rows so a prior default cannot leak them.
            cursor.execute(f'UPDATE {table} SET company_code = ?', (company_code,))

        # Price override keys must be unique inside a company, not globally.
        # The old tables had PRIMARY KEY(key), which made a second company
        # unable to save an override with the same calculator key.
        price_scope_migration = 'calculator_price_override_company_key_v1'
        if not cursor.execute(
            'SELECT 1 FROM company_data_migrations WHERE version = ?',
            (price_scope_migration,),
        ).fetchone():
            for table in (
                'metal_price_overrides', 'interior_price_overrides',
                'interior_catalog_overrides', 'shared_material_overrides',
            ):
                columns = {row['name'] for row in cursor.execute(f'PRAGMA table_info({table})').fetchall()}
                if not columns:
                    continue
                if 'company_code' not in columns:
                    cursor.execute(
                        f"ALTER TABLE {table} ADD COLUMN company_code TEXT NOT NULL DEFAULT '{ENTRANCE_INTERIOR_COMPANY_CODE}'"
                    )
                temp_table = f'{table}_company_key_migration'
                cursor.execute(f'DROP TABLE IF EXISTS {temp_table}')
                cursor.execute(f'''
                    CREATE TABLE {temp_table} (
                        key TEXT NOT NULL,
                        value REAL NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_by INTEGER,
                        company_code TEXT NOT NULL DEFAULT '{ENTRANCE_INTERIOR_COMPANY_CODE}',
                        PRIMARY KEY (company_code, key),
                        FOREIGN KEY (updated_by) REFERENCES users(id)
                    )
                ''')
                cursor.execute(f'''
                    INSERT INTO {temp_table} (key, value, updated_at, updated_by, company_code)
                    SELECT key, value, updated_at, updated_by, company_code FROM {table}
                ''')
                cursor.execute(f'DROP TABLE {table}')
                cursor.execute(f'ALTER TABLE {temp_table} RENAME TO {table}')
            cursor.execute(
                'INSERT INTO company_data_migrations (version) VALUES (?)',
                (price_scope_migration,),
            )

        fire_tables = (
            'naryad_template_rows', 'naryad_template_bindings',
            'naryad_template_images', 'door_scheme_offsets',
        )
        for table in fire_tables:
            columns = {row['name'] for row in cursor.execute(f'PRAGMA table_info({table})').fetchall()}
            if not columns:
                continue
            if 'company_code' not in columns:
                cursor.execute(
                    f"ALTER TABLE {table} ADD COLUMN company_code TEXT NOT NULL DEFAULT '{FIRE_COMPANY_CODE}'"
                )
            cursor.execute(f'UPDATE {table} SET company_code = ?', (FIRE_COMPANY_CODE,))

        label_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(label_overrides)').fetchall()}
        if label_columns:
            if 'company_code' not in label_columns:
                cursor.execute(
                    "ALTER TABLE label_overrides ADD COLUMN company_code TEXT NOT NULL DEFAULT 'fire_doors'"
                )
            cursor.execute('''
                UPDATE label_overrides
                SET company_code = CASE
                    WHEN key LIKE 'naryad_cells::%' THEN ?
                    ELSE ?
                END
            ''', (FIRE_COMPANY_CODE, ENTRANCE_INTERIOR_COMPANY_CODE))
        conn.commit()

def init_db():
    """Инициализация базы данных"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # Таблица пользователей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'manager', 'production', 'director', 'head_sales', 'assembler')),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Миграция: поддержка ролей head_sales и assembler в CHECK constraint таблицы users
        try:
            user_sql = cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
            if user_sql and ("'head_sales'" not in user_sql[0] or "'assembler'" not in user_sql[0]):
                cursor.execute("PRAGMA foreign_keys=OFF")
                cursor.execute("""
                    CREATE TABLE users_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL,
                        full_name TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('admin', 'manager', 'production', 'director', 'head_sales', 'assembler')),
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        phone TEXT DEFAULT "",
                        email TEXT DEFAULT "",
                        platform_admin INTEGER NOT NULL DEFAULT 0
                    )
                """)
                cursor.execute("""
                    INSERT INTO users_new (id, username, password_hash, full_name, role, created_at, phone, email, platform_admin)
                    SELECT id, username, password_hash, full_name, role, created_at, COALESCE(phone, ""), COALESCE(email, ""), COALESCE(platform_admin, 0)
                    FROM users
                """)
                cursor.execute("DROP TABLE users")
                cursor.execute("ALTER TABLE users_new RENAME TO users")
                cursor.execute("PRAGMA foreign_keys=ON")
        except Exception:
            pass

        # Миграция: телефон/email менеджера (для подстановки личных контактов в КП)
        existing_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(users)').fetchall()}
        if 'phone' not in existing_columns:
            cursor.execute('ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ""')
        if 'email' not in existing_columns:
            cursor.execute('ALTER TABLE users ADD COLUMN email TEXT DEFAULT ""')
        if 'platform_admin' not in existing_columns:
            cursor.execute('ALTER TABLE users ADD COLUMN platform_admin INTEGER NOT NULL DEFAULT 0')
        conn.commit()

        # Таблица справочника цен
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS prices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                item_name TEXT NOT NULL,
                price REAL NOT NULL,
                unit TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        
        # Таблица фурнитуры
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS hardware (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                price REAL NOT NULL,
                description TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Таблица расчетов
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS calculations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                calculation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                door_type TEXT NOT NULL,
                door_subtype TEXT,
                width REAL NOT NULL,
                height REAL NOT NULL,
                panels INTEGER NOT NULL,
                opening_type TEXT,
                opening_side TEXT,
                metal_thickness REAL,
                metal_sheets REAL,
                metal_weight REAL,
                metal_cost REAL,
                insulation_type TEXT,
                insulation_cost REAL,
                hardware_cost REAL,
                painting_cost REAL,
                labor_cost REAL,
                overhead_cost REAL,
                total_cost REAL NOT NULL,
                margin_percent REAL DEFAULT 15,
                selling_price REAL NOT NULL,
                profit REAL NOT NULL,
                notes TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Таблица коммерческих предложений
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS commercial_proposals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                calculation_id INTEGER NOT NULL,
                kp_number TEXT UNIQUE NOT NULL,
                customer_name TEXT NOT NULL,
                contact_person TEXT,
                kp_date DATE NOT NULL,
                valid_until DATE,
                payment_terms TEXT,
                production_days INTEGER DEFAULT 10,
                notes TEXT,
                status TEXT DEFAULT 'draft' CHECK(status IN ('draft', 'sent', 'approved', 'rejected')),
                total_amount REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER,
                FOREIGN KEY (calculation_id) REFERENCES calculations(id),
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')
        
        # Таблица позиций КП
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS kp_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kp_id INTEGER NOT NULL,
                item_number INTEGER NOT NULL,
                door_description TEXT NOT NULL,
                width REAL,
                height REAL,
                panels INTEGER,
                metal_thickness REAL,
                opening_type TEXT,
                opening_side TEXT,
                has_nizhnik BOOLEAN,
                has_threshold BOOLEAN,
                color_ral TEXT,
                glazing TEXT,
                hardware TEXT,
                quantity INTEGER DEFAULT 1,
                unit_price REAL NOT NULL,
                total_price REAL NOT NULL,
                production_days INTEGER,
                notes TEXT,
                FOREIGN KEY (kp_id) REFERENCES commercial_proposals(id)
            )
        ''')

        # Миграция: полный набор исходных параметров позиции (JSON) — нужен, чтобы
        # из сохранённого КП можно было один в один пересобрать наряд-заказ/паспорт,
        # а не только показать текстовое описание.
        kp_items_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(kp_items)').fetchall()}
        if 'params_json' not in kp_items_columns:
            cursor.execute('ALTER TABLE kp_items ADD COLUMN params_json TEXT')

        # Миграция: то же самое для истории расчётов — без полного снимка параметров
        # сохранённый расчёт нельзя один в один использовать как позицию КП (только
        # то, что есть в плоских колонках — без остекления/фрамуги/решёток и т.п.).
        calc_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(calculations)').fetchall()}
        if 'params_json' not in calc_columns:
            cursor.execute('ALTER TABLE calculations ADD COLUMN params_json TEXT')

        # Входные двери используют отдельную company-scoped историю: общая
        # таблица calculations и её legacy API принадлежат контуру ПП.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS entrance_calculations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                calculation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                door_type TEXT NOT NULL,
                width REAL NOT NULL,
                height REAL NOT NULL,
                batch_qty INTEGER NOT NULL DEFAULT 1,
                total_cost REAL NOT NULL,
                selling_price REAL NOT NULL,
                notes TEXT DEFAULT '',
                params_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                price_snapshot_json TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_entrance_calculations_company_date
            ON entrance_calculations(company_code, calculation_date DESC)
        ''')

        # Таблица клиентов — раньше customer_name в КП был просто текстом без связи
        # между разными КП одного клиента; теперь это отдельная сущность.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                contact_person TEXT,
                phone TEXT,
                email TEXT,
                inn TEXT,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Миграция: привязка КП к клиенту. Старые КП получат client_id = NULL —
        # автоматический бэкфилл по текстовому совпадению customer_name сознательно
        # не делаем (ненадёжно), customer_name как текстовое поле остаётся как есть.
        cp_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(commercial_proposals)').fetchall()}
        if 'client_id' not in cp_columns:
            cursor.execute('ALTER TABLE commercial_proposals ADD COLUMN client_id INTEGER REFERENCES clients(id)')

        # Единый лог сгенерированных файлов (КП/наряд/паспорт) — чтобы у клиента
        # была видна вся история документов в одном месте, а не только в файлах на
        # диске (kp_output/naryad_output/pasport_output).
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER,
                kp_id INTEGER,
                doc_type TEXT NOT NULL CHECK(doc_type IN ('kp_excel', 'naryad', 'pasport')),
                file_path TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER,
                FOREIGN KEY (client_id) REFERENCES clients(id),
                FOREIGN KEY (kp_id) REFERENCES commercial_proposals(id),
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')
        conn.commit()

        # Миграция: doc_type допускал только kp_excel/naryad/pasport — добавляем
        # steklo_report (отчёт по заполнениям стеклопакетов, client_id/kp_id=NULL,
        # не привязан к клиенту/КП — внутренний документ НГ-Групп → БДК). 2026-09-14.
        # SQLite не даёт менять CHECK через ALTER TABLE — пересоздаём таблицу.
        row = cursor.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='documents'"
        ).fetchone()
        if row and 'steklo_report' not in row['sql']:
            cursor.execute('ALTER TABLE documents RENAME TO documents_old')
            cursor.execute('''
                CREATE TABLE documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER,
                    kp_id INTEGER,
                    doc_type TEXT NOT NULL CHECK(doc_type IN
                        ('kp_excel', 'naryad', 'pasport', 'steklo_report')),
                    file_path TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    created_by INTEGER,
                    FOREIGN KEY (client_id) REFERENCES clients(id),
                    FOREIGN KEY (kp_id) REFERENCES commercial_proposals(id),
                    FOREIGN KEY (created_by) REFERENCES users(id)
                )
            ''')
            cursor.execute('''
                INSERT INTO documents
                    (id, client_id, kp_id, doc_type, file_path, created_at, created_by)
                SELECT id, client_id, kp_id, doc_type, file_path, created_at, created_by
                FROM documents_old
            ''')
            cursor.execute('DROP TABLE documents_old')
            conn.commit()

        # Заказы — сущность ШИРЕ одного КП (может включать несколько КП/наряд/паспорт как
        # этапы одного заказа), со своим ТЗ (файл) и комментарием. Стадия заказа не связана
        # со статусом КП (commercial_proposals.status) — своя независимая цепочка, включающая
        # производственные этапы после утверждения.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                ts_file_path TEXT,
                notes TEXT,
                stage TEXT NOT NULL DEFAULT 'new'
                    CHECK(stage IN ('new', 'kp_sent', 'approved', 'in_production',
                                     'ready', 'shipped', 'cancelled')),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER,
                FOREIGN KEY (client_id) REFERENCES clients(id),
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')

        # Миграция: привязка КП к заказу — nullable, КП можно создавать и без заказа
        # (обратная совместимость с уже существующими КП и со старым процессом).
        if 'order_id' not in cp_columns:
            cursor.execute('ALTER TABLE commercial_proposals ADD COLUMN order_id INTEGER REFERENCES orders(id)')

        # История смены стадий заказа — раньше не велась вообще (orders.stage — просто
        # мутируемая колонка). Старые заказы получат первую запись только со следующей сменой
        # стадии — задним числом не восстанавливаем (данных нет).
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS order_stage_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                stage TEXT NOT NULL,
                changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                changed_by INTEGER,
                FOREIGN KEY (order_id) REFERENCES orders(id),
                FOREIGN KEY (changed_by) REFERENCES users(id)
            )
        ''')

        # Журнал ручных действий над заказом (снятие с производства, отвязка от
        # Bitrix, отмена, замена) — чтобы по истории заказа было видно, что и
        # когда с ним делали вручную. При удалении заказа записи не мешают:
        # order_id обнуляется (ON DELETE SET NULL).
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS order_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER,
                action TEXT NOT NULL,
                detail TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER,
                company_code TEXT NOT NULL DEFAULT 'fire_doors',
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE SET NULL,
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')

        # Мост синхронизации с Bitrix24 (2026-08-05, решение пользователя — лёгкий
        # однонаправленный мост вместо полного переезда, см. память
        # project_bitrix_sync_bridge_2026_08_05): заказ/клиент опционально привязаны к
        # сделке/компании Bitrix — используется для того, чтобы не плодить дубли при
        # повторном опросе (сопоставление по id, НЕ по имени).
        order_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(orders)').fetchall()}
        if 'bitrix_deal_id' not in order_columns:
            cursor.execute('ALTER TABLE orders ADD COLUMN bitrix_deal_id TEXT')
        for col_name in ['launch_date', 'ready_date', 'ship_date', 'invoice_num', 'starting_shield_num', 'client_name', 'contract_num', 'kp_snapshot_hash', 'kp_generated_at', 'kp_sent_hash']:
            if col_name not in order_columns:
                cursor.execute(f'ALTER TABLE orders ADD COLUMN {col_name} TEXT')
        if 'archived_at' not in order_columns:
            cursor.execute('ALTER TABLE orders ADD COLUMN archived_at TEXT')
        if 'archived_by' not in order_columns:
            cursor.execute('ALTER TABLE orders ADD COLUMN archived_by INTEGER')
        if 'assigned_to' not in order_columns:
            cursor.execute('ALTER TABLE orders ADD COLUMN assigned_to INTEGER')
            cursor.execute('UPDATE orders SET assigned_to = created_by WHERE assigned_to IS NULL')
        # Связь «заказ заменён другим»: нужна, когда заказ уже ушёл в производство,
        # а исходные данные изменились (например, клиент выдал другой счёт) —
        # старый заказ отменяется, новый создаётся копией, оба связаны между собой.
        if 'replaces_order_id' not in order_columns:
            cursor.execute('ALTER TABLE orders ADD COLUMN replaces_order_id INTEGER')
        if 'replaced_by_order_id' not in order_columns:
            cursor.execute('ALTER TABLE orders ADD COLUMN replaced_by_order_id INTEGER')
        # Наценка/скидка по заказу в целом: процент и рубли на весь заказ.
        # Хранится в заказе, поэтому применяется и к дверям, добавленным позже.
        if 'markup_pct' not in order_columns:
            cursor.execute('ALTER TABLE orders ADD COLUMN markup_pct REAL NOT NULL DEFAULT 0')
        if 'markup_rub' not in order_columns:
            cursor.execute('ALTER TABLE orders ADD COLUMN markup_rub REAL NOT NULL DEFAULT 0')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                item_number INTEGER NOT NULL,
                door_description TEXT NOT NULL,
                client_marking TEXT DEFAULT '',
                width INTEGER NOT NULL,
                height INTEGER NOT NULL,
                panels INTEGER NOT NULL DEFAULT 1,
                quantity INTEGER NOT NULL DEFAULT 1,
                unit_cost REAL NOT NULL DEFAULT 0,
                base_unit_price REAL,
                markup_pct REAL NOT NULL DEFAULT 0,
                markup_rub REAL NOT NULL DEFAULT 0,
                unit_price REAL NOT NULL DEFAULT 0,
                total_price REAL NOT NULL DEFAULT 0,
                production_days INTEGER DEFAULT 10,
                notes TEXT,
                params_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
            )
        ''')

        order_item_cols = {row['name'] for row in cursor.execute('PRAGMA table_info(order_items)').fetchall()}
        if 'client_marking' not in order_item_cols:
            cursor.execute("ALTER TABLE order_items ADD COLUMN client_marking TEXT DEFAULT ''")
        # Цена до наценок и наценка/скидка позиции (процент и рубли за штуку).
        # Итоговые unit_price/total_price всегда пересчитываются от них, чтобы
        # заказную наценку можно было менять в любой момент.
        if 'base_unit_price' not in order_item_cols:
            cursor.execute('ALTER TABLE order_items ADD COLUMN base_unit_price REAL')
            cursor.execute('UPDATE order_items SET base_unit_price = unit_price WHERE base_unit_price IS NULL')
        if 'markup_pct' not in order_item_cols:
            cursor.execute('ALTER TABLE order_items ADD COLUMN markup_pct REAL NOT NULL DEFAULT 0')
        if 'markup_rub' not in order_item_cols:
            cursor.execute('ALTER TABLE order_items ADD COLUMN markup_rub REAL NOT NULL DEFAULT 0')

        client_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(clients)').fetchall()}
        if 'bitrix_company_id' not in client_columns:
            cursor.execute('ALTER TABLE clients ADD COLUMN bitrix_company_id TEXT')

        # Общие key-value настройки интеграций (секрет вебхука, STAGE_ID стадии
        # «Просчёт», таймстамп последней проверки — троттлинг автопроверки). Не
        # переиспользуем base_prices — та таблица типизирована под числовые цены
        # (value REAL, display_name/unit обязательны), семантически не подходит.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS integration_settings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_name TEXT UNIQUE NOT NULL,
                value TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')

        # Реестр номеров шильд ПП-дверей — для дверей, посчитанных в приложении
        # (выдаётся из формы паспорта), И для дверей «мимо калькулятора» (выдаётся
        # вручную, без заказа/КП — только комментарий). Раньше номер был просто
        # пустым текстовым полем в форме паспорта/наряда — без сохранения, без
        # проверки на повтор, чисто на памяти менеджера. Решение пользователя
        # 2026-08-10: не Google Sheets (номера всегда выдают люди с доступом к
        # самому приложению) — реестр только в БД.
        #
        # УНИКАЛЬНОСТЬ — НЕ (number) сам по себе, а (number, cert_type)! Разбор
        # реального файла «Шильды.xlsx» (477 строк истории, тот же день) показал:
        # номер уникален только В ПРЕДЕЛАХ типа сертификата (El/EI60 — своя
        # последовательность 1..388, ElS/EIS60 — своя отдельная 1..89, независимо
        # пересекаются в сырых цифрах). Первая версия схемы имела глобальный
        # UNIQUE(number) — это было НЕВЕРНО, подтверждено пользователем.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shield_numbers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                number INTEGER NOT NULL,
                cert_type TEXT NOT NULL,
                assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                assigned_by INTEGER,
                order_id INTEGER,
                invoice_number TEXT,
                client_name TEXT,
                item_description TEXT,
                source TEXT NOT NULL CHECK(source IN ('pasport', 'manual', 'import')),
                notes TEXT,
                UNIQUE(number, cert_type),
                FOREIGN KEY (assigned_by) REFERENCES users(id),
                FOREIGN KEY (order_id) REFERENCES orders(id)
            )
        ''')

        # История правок реестра шильд: номер шильды не перевыдаётся (он уже
        # напечатан/на изделии), но счёт клиента может измениться — тогда
        # правится счёт, а прежнее значение остаётся здесь.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shield_number_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shield_id INTEGER NOT NULL,
                field TEXT NOT NULL,
                old_value TEXT,
                new_value TEXT,
                changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                changed_by INTEGER,
                FOREIGN KEY (shield_id) REFERENCES shield_numbers(id) ON DELETE CASCADE,
                FOREIGN KEY (changed_by) REFERENCES users(id)
            )
        ''')

        # Заказы стеклопакетов от продажников — очередь на производство. Продажник
        # собирает позиции в упрощённом конструкторе (без себестоимости, см.
        # steklo_sales_order_page в app.py) и отправляет; позиции хранятся одним
        # JSON-блобом (items_json — та же структура строки, что и в
        # steklo_report_rows: filling/nonstd/height_mm/width_mm/qty/packet_type/
        # glasses/spacers/tempers), т.к. это просто очередь на импорт, а не сущность
        # с собственными отчётами/связями — реляционная таблица позиций здесь
        # избыточна (ср. calculations.raw_data). Производство импортирует заказ на
        # странице «Калькулятор стеклопакета» (steklo_order_page) — позиции
        # копируются в steklo_report_rows для просчёта себестоимости и наценки,
        # статус переходит new -> imported. 2026-09-14.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS steklo_sales_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_no TEXT,
                items_json TEXT NOT NULL,
                note TEXT,
                status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new', 'imported')),
                created_by INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                imported_by INTEGER,
                imported_at TIMESTAMP,
                FOREIGN KEY (created_by) REFERENCES users(id),
                FOREIGN KEY (imported_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('PRAGMA table_info(steklo_sales_orders)')
        steklo_cols = [col[1] for col in cursor.fetchall()]
        if 'prod_status' not in steklo_cols:
            cursor.execute("ALTER TABLE steklo_sales_orders ADD COLUMN prod_status TEXT DEFAULT 'queued'")
        if 'prod_status_updated_at' not in steklo_cols:
            cursor.execute("ALTER TABLE steklo_sales_orders ADD COLUMN prod_status_updated_at TIMESTAMP")
        if 'prod_status_updated_by' not in steklo_cols:
            cursor.execute("ALTER TABLE steklo_sales_orders ADD COLUMN prod_status_updated_by INTEGER")
        if 'bitrix_spa_item_id' not in steklo_cols:
            cursor.execute("ALTER TABLE steklo_sales_orders ADD COLUMN bitrix_spa_item_id TEXT")
        # Отмена и замена заказа стеклопакетов: статус ограничен CHECK ('new',
        # 'imported'), поэтому отмена хранится отдельной отметкой, а замена —
        # ссылкой на новый заказ.
        if 'cancelled_at' not in steklo_cols:
            cursor.execute("ALTER TABLE steklo_sales_orders ADD COLUMN cancelled_at TIMESTAMP")
        if 'cancelled_by' not in steklo_cols:
            cursor.execute("ALTER TABLE steklo_sales_orders ADD COLUMN cancelled_by INTEGER")
        if 'replaced_by_order_id' not in steklo_cols:
            cursor.execute("ALTER TABLE steklo_sales_orders ADD COLUMN replaced_by_order_id INTEGER")

        # Сборочные партии этикеток (для поштучной печати на Godex G500 и QR-листов А4)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS label_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_num TEXT NOT NULL,
                source_filename TEXT,
                orientation TEXT NOT NULL DEFAULT 'horizontal',
                total_doors INTEGER NOT NULL DEFAULT 0,
                printed_doors INTEGER NOT NULL DEFAULT 0,
                created_by INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                company_code TEXT NOT NULL DEFAULT 'fire_doors',
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS label_batch_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL,
                seq_num INTEGER NOT NULL,
                scan_code TEXT NOT NULL UNIQUE,
                door_num TEXT,
                fields_json TEXT NOT NULL,
                printed_count INTEGER NOT NULL DEFAULT 0,
                last_printed_at TIMESTAMP,
                last_printed_by INTEGER,
                FOREIGN KEY (batch_id) REFERENCES label_batches(id) ON DELETE CASCADE,
                FOREIGN KEY (last_printed_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_label_batch_items_scan_code ON label_batch_items(scan_code)')
        batch_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(label_batches)')}
        if 'order_id' not in batch_columns:
            cursor.execute('ALTER TABLE label_batches ADD COLUMN order_id INTEGER REFERENCES orders(id) ON DELETE SET NULL')
        if 'packing_order_signature' not in batch_columns:
            cursor.execute('ALTER TABLE label_batches ADD COLUMN packing_order_signature TEXT')
        label_columns = {row['name'] for row in cursor.execute('PRAGMA table_info(label_batch_items)')}
        if 'packed_at' not in label_columns:
            cursor.execute('ALTER TABLE label_batch_items ADD COLUMN packed_at TEXT')
        if 'packed_by' not in label_columns:
            cursor.execute('ALTER TABLE label_batch_items ADD COLUMN packed_by INTEGER REFERENCES users(id)')
        if 'order_item_id' not in label_columns:
            cursor.execute('ALTER TABLE label_batch_items ADD COLUMN order_item_id INTEGER REFERENCES order_items(id) ON DELETE SET NULL')

        # Additive company ownership for business rows. The default deliberately
        # keeps legacy Streamlit writes in the existing fire-door workspace.
        # New company modules must pass an explicit company_code and scope every
        # read/write by it before they persist any non-fire data.
        for table_name in (
            'calculations', 'commercial_proposals', 'kp_items', 'clients',
            'documents', 'orders', 'order_stage_history', 'order_items',
            'shield_numbers', 'steklo_sales_orders', 'integration_settings',
        ):
            columns = {row['name'] for row in cursor.execute(
                f'PRAGMA table_info({table_name})'
            ).fetchall()}
            if 'company_code' not in columns:
                cursor.execute(
                    f"ALTER TABLE {table_name} ADD COLUMN company_code TEXT NOT NULL DEFAULT 'fire_doors'"
                )

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS company_data_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Replace the legacy global key constraint so each company can keep an
        # independent integration secret/configuration under the same key.
        integration_scope_migration = 'integration_settings_company_key_v1'
        if not cursor.execute(
            'SELECT 1 FROM company_data_migrations WHERE version = ?',
            (integration_scope_migration,),
        ).fetchone():
            cursor.execute('ALTER TABLE integration_settings RENAME TO integration_settings_legacy')
            cursor.execute('''
                CREATE TABLE integration_settings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key_name TEXT NOT NULL,
                    value TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_by INTEGER,
                    company_code TEXT NOT NULL DEFAULT 'fire_doors',
                    UNIQUE(company_code, key_name),
                    FOREIGN KEY (updated_by) REFERENCES users(id)
                )
            ''')
            cursor.execute('''
                INSERT INTO integration_settings
                    (id, key_name, value, updated_at, updated_by, company_code)
                SELECT id, key_name, value, updated_at, updated_by, company_code
                FROM integration_settings_legacy
            ''')
            cursor.execute('DROP TABLE integration_settings_legacy')
            cursor.execute(
                'INSERT INTO company_data_migrations (version) VALUES (?)',
                (integration_scope_migration,),
            )

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS company_data_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        legacy_owner_migration = 'legacy_company_ownership_v1'
        if not cursor.execute(
            'SELECT 1 FROM company_data_migrations WHERE version = ?',
            (legacy_owner_migration,),
        ).fetchone():
            _classify_legacy_company_rows(cursor)
            cursor.execute(
                'INSERT INTO company_data_migrations (version) VALUES (?)',
                (legacy_owner_migration,),
            )

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS production_schedule (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                order_item_id INTEGER NOT NULL,
                schedule_date TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                notes TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER,
                company_code TEXT NOT NULL DEFAULT 'fire_doors',
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
                FOREIGN KEY (order_item_id) REFERENCES order_items(id) ON DELETE CASCADE
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS production_daily_capacity (
                date TEXT PRIMARY KEY,
                capacity INTEGER NOT NULL DEFAULT 45,
                notes TEXT DEFAULT '',
                company_code TEXT NOT NULL DEFAULT 'fire_doors'
            )
        ''')

        conn.commit()

        # Создаем админа по умолчанию, если его нет
        cursor.execute('SELECT COUNT(*) FROM users WHERE username = ?', ('admin',))
        if cursor.fetchone()[0] == 0:
            password_hash = bcrypt.hashpw('admin123'.encode('utf-8'), bcrypt.gensalt())
            cursor.execute('''
                INSERT INTO users (username, password_hash, full_name, role)
                VALUES (?, ?, ?, ?)
            ''', ('admin', password_hash.decode('utf-8'), 'Администратор', 'admin'))
            conn.commit()
        # Системный администратор может настраивать членство между компаниями.
        # Это не даёт ему доступ к данным другой компании без отдельного членства.
        cursor.execute("UPDATE users SET platform_admin = 1 WHERE username = 'admin'")
        conn.commit()

        # PRAGMA производительности: WAL-режим, нормальная синхронизация, таймаут 30 сек
        old_iso = conn.isolation_level
        conn.isolation_level = None
        cursor.execute("PRAGMA journal_mode = WAL;")
        conn.isolation_level = old_iso

        cursor.execute("PRAGMA synchronous = NORMAL;")
        cursor.execute("PRAGMA busy_timeout = 30000;")

        # Критические индексы для масштабируемости БД при росте до сотен тысяч позиций
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_order_items_company ON order_items(company_code);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_company_stage ON orders(company_code, stage);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_client_id ON orders(client_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_kp_items_kp_id ON kp_items(kp_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_stage_history_order ON order_stage_history(order_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_kp_id ON documents(kp_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_client_id ON documents(client_id);")

        conn.commit()
    init_company_access()
    init_base_prices()
    init_metal_prices()
    init_interior_prices()
    init_interior_catalog_prices()
    init_interior_recipe_overrides()
    init_shared_material_prices()
    init_label_overrides()
    init_custom_interior_hardware()
    init_naryad_template()
    _migrate_calculator_reference_ownership()

COMPANY_PERMISSION_CODES = (
    'calculator.pp.view', 'calculator.pp.calculate', 'calculator.pp.history.view',
    'calculator.entrance.view', 'calculator.entrance.calculate',
    'calculator.interior.view', 'calculator.interior.calculate',
    'orders.view', 'orders.edit', 'orders.manage', 'production.view', 'production.manage',
    'prices.view', 'prices.edit', 'settings.view', 'settings.edit', 'history.view',
    'documents.export', 'glass.request', 'analytics.view', 'users.manage',
    'labels.assembly',
)

COMPANY_ROLE_PERMISSION_DEFAULTS = {
    'fire_doors': {
        'admin': set(COMPANY_PERMISSION_CODES),
        'director': set(COMPANY_PERMISSION_CODES),
        'head_sales': {
            'calculator.pp.view', 'calculator.pp.calculate', 'orders.view', 'orders.edit',
            'documents.export', 'glass.request', 'prices.view', 'prices.edit', 'settings.view', 'settings.edit',
            'labels.assembly',
        },
        'manager': {
            'calculator.pp.view', 'calculator.pp.calculate', 'orders.view', 'orders.edit',
            'documents.export', 'glass.request', 'prices.view', 'settings.view',
            'labels.assembly',
        },
        'production': {
            'calculator.pp.view', 'history.view', 'glass.request',
            'orders.view', 'orders.edit', 'orders.manage', 'production.view', 'production.manage',
            'documents.export', 'settings.view',
            'labels.assembly',
        },
        'assembler': {
            'labels.assembly',
        },
    },
    'entrance_interior': {
        'admin': set(COMPANY_PERMISSION_CODES),
        'director': set(COMPANY_PERMISSION_CODES),
        'head_sales': {
            'calculator.entrance.view', 'calculator.entrance.calculate',
            'calculator.interior.view', 'calculator.interior.calculate',
            'history.view', 'documents.export', 'orders.view', 'orders.edit',
            'prices.view', 'prices.edit', 'settings.view', 'settings.edit',
        },
        'manager': {
            'calculator.entrance.view', 'calculator.entrance.calculate',
            'calculator.interior.view', 'calculator.interior.calculate',
            'history.view', 'documents.export', 'orders.view', 'orders.edit',
        },
        'production': {
            'orders.view', 'orders.manage', 'production.view', 'production.manage',
            'documents.export',
        },
        'assembler': {
            'labels.assembly',
        },
    },
}


def init_company_access():
    """Аддитивная миграция основы доступа по компаниям.

    Текущие пользователи и существующая работа Calc_dev остаются в компании
    противопожарных дверей. Вторая компания создаётся пустой; членство в ней
    выдаётся только явно.
    """
    companies = (
        ('fire_doors', 'Противопожарные двери'),
        ('entrance_interior', 'Входные и межкомнатные двери'),
    )
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute('''
            CREATE TABLE IF NOT EXISTS companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS user_company_memberships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                company_id INTEGER NOT NULL,
                role_override TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                granted_by INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, company_id),
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (granted_by) REFERENCES users(id)
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS company_role_permissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                permission_code TEXT NOT NULL,
                allowed INTEGER NOT NULL DEFAULT 0,
                updated_by INTEGER,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(company_id, role, permission_code),
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        cur.execute('''
            CREATE TABLE IF NOT EXISTS company_user_permission_overrides (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                company_id INTEGER NOT NULL,
                permission_code TEXT NOT NULL,
                allowed INTEGER NOT NULL,
                changed_by INTEGER,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, company_id, permission_code),
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (changed_by) REFERENCES users(id)
            )
        ''')
        for code, name in companies:
            cur.execute(
                'INSERT OR IGNORE INTO companies (code, name) VALUES (?, ?)',
                (code, name),
            )
        company_ids = {
            row['code']: row['id']
            for row in cur.execute('SELECT id, code FROM companies').fetchall()
        }
        roles = ('admin', 'director', 'manager', 'production', 'head_sales', 'assembler')
        for company_code, role_map in COMPANY_ROLE_PERMISSION_DEFAULTS.items():
            company_id = company_ids[company_code]
            for role in roles:
                allowed_codes = role_map.get(role, set())
                for permission_code in COMPANY_PERMISSION_CODES:
                    cur.execute('''
                    INSERT INTO company_role_permissions
                            (company_id, role, permission_code, allowed)
                        VALUES (?, ?, ?, ?)
                    ON CONFLICT(company_id, role, permission_code) DO UPDATE SET
                        allowed = excluded.allowed
                    ''', (company_id, role, permission_code, int(permission_code in allowed_codes)))
        fire_company_id = company_ids['fire_doors']
        cur.execute('''
            INSERT OR IGNORE INTO user_company_memberships (user_id, company_id, role_override)
            SELECT id, ?, NULL FROM users
        ''', (fire_company_id,))
        conn.commit()


def get_user_company_access(user_id, company_code):
    """Возвращает членство и вычисленные права пользователя в одной компании."""
    with get_db_connection() as conn:
        cur = conn.cursor()
        row = cur.execute('''
            SELECT c.id AS company_id, c.code AS company_code, c.name AS company_name,
                   m.role_override, m.is_active AS membership_active, u.role AS user_role
            FROM user_company_memberships m
            JOIN companies c ON c.id = m.company_id
            JOIN users u ON u.id = m.user_id
            WHERE m.user_id = ? AND c.code = ? AND c.is_active = 1
        ''', (user_id, company_code)).fetchone()
        if not row or not row['membership_active']:
            return None
        role = row['role_override'] or row['user_role']
        permissions = {
            p['permission_code']: bool(p['allowed'])
            for p in cur.execute('''
                SELECT permission_code, allowed FROM company_role_permissions
                WHERE company_id = ? AND role = ?
            ''', (row['company_id'], role)).fetchall()
        }
        role_permissions = dict(permissions)
        overrides = cur.execute('''
            SELECT permission_code, allowed FROM company_user_permission_overrides
            WHERE user_id = ? AND company_id = ?
        ''', (user_id, row['company_id'])).fetchall()
        for override in overrides:
            permissions[override['permission_code']] = bool(override['allowed'])
        permission_overrides = {
            override['permission_code']: bool(override['allowed'])
            for override in overrides
        }
        return {
            'code': row['company_code'],
            'name': row['company_name'],
            'role': role,
            'permissions': permissions,
            'role_permissions': role_permissions,
            'permission_overrides': permission_overrides,
        }


def get_user_companies(user_id):
    """Активные компании пользователя с правами, вычисленными по его роли."""
    with get_db_connection() as conn:
        cur = conn.cursor()
        codes = [row['code'] for row in cur.execute('''
            SELECT c.code FROM user_company_memberships m
            JOIN companies c ON c.id = m.company_id
            WHERE m.user_id = ? AND m.is_active = 1 AND c.is_active = 1
            ORDER BY c.name
        ''', (user_id,)).fetchall()]
    return [access for code in codes if (access := get_user_company_access(user_id, code))]


def get_company_members(company_code):
    """List active accounts in one company without returning unrelated users."""
    with get_db_connection() as conn:
        rows = conn.execute('''
            SELECT u.id, u.username, u.full_name, COALESCE(m.role_override, u.role) AS role
            FROM users u
            JOIN user_company_memberships m ON m.user_id = u.id AND m.is_active = 1
            JOIN companies c ON c.id = m.company_id AND c.is_active = 1
            WHERE c.code = ?
            ORDER BY u.full_name, u.username
        ''', (company_code,)).fetchall()
        return [dict(row) for row in rows]


def grant_user_company_membership(user_id, company_code, role, granted_by=None):
    if role not in ('admin', 'director', 'manager', 'production', 'head_sales', 'assembler'):
        return False
    with get_db_connection() as conn:
        cur = conn.cursor()
        company = cur.execute(
            'SELECT id FROM companies WHERE code = ? AND is_active = 1', (company_code,)
        ).fetchone()
        user = cur.execute('SELECT id FROM users WHERE id = ?', (user_id,)).fetchone()
        if not company or not user:
            return False
        cur.execute('''
            INSERT INTO user_company_memberships
                (user_id, company_id, role_override, is_active, granted_by)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(user_id, company_id) DO UPDATE SET
                role_override = excluded.role_override,
                is_active = 1,
                granted_by = excluded.granted_by
        ''', (user_id, company['id'], role, granted_by))
        conn.commit()
        return True


def revoke_user_company_membership(user_id, company_code):
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute('''
            UPDATE user_company_memberships SET is_active = 0
            WHERE user_id = ? AND company_id = (SELECT id FROM companies WHERE code = ?)
        ''', (user_id, company_code))
        changed = cur.rowcount > 0
        conn.commit()
        return changed


def set_user_company_permission(user_id, company_code, permission_code, allowed, changed_by=None):
    if permission_code not in COMPANY_PERMISSION_CODES:
        return False
    with get_db_connection() as conn:
        cur = conn.cursor()
        company = cur.execute(
            'SELECT id FROM companies WHERE code = ? AND is_active = 1', (company_code,)
        ).fetchone()
        membership = cur.execute('''
            SELECT id FROM user_company_memberships
            WHERE user_id = ? AND company_id = ? AND is_active = 1
        ''', (user_id, company['id'] if company else -1)).fetchone()
        if not company or not membership:
            return False
        cur.execute('''
            INSERT INTO company_user_permission_overrides
                (user_id, company_id, permission_code, allowed, changed_by, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id, company_id, permission_code) DO UPDATE SET
                allowed = excluded.allowed,
                changed_by = excluded.changed_by,
                updated_at = CURRENT_TIMESTAMP
        ''', (user_id, company['id'], permission_code, int(bool(allowed)), changed_by))
        conn.commit()
        return True


def clear_user_company_permission(user_id, company_code, permission_code):
    if permission_code not in COMPANY_PERMISSION_CODES:
        return False
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute('''
            DELETE FROM company_user_permission_overrides
            WHERE user_id = ? AND permission_code = ?
              AND company_id = (SELECT id FROM companies WHERE code = ?)
        ''', (user_id, permission_code, company_code))
        changed = cur.rowcount > 0
        conn.commit()
        return changed


def is_platform_admin(user_id):
    with get_db_connection() as conn:
        row = conn.execute(
            'SELECT platform_admin FROM users WHERE id = ?', (user_id,)
        ).fetchone()
        return bool(row and row['platform_admin'])


def authenticate_user(username, password):
    """Аутентификация пользователя"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
        user = cursor.fetchone()
        
        if user and bcrypt.checkpw(password.encode('utf-8'), user['password_hash'].encode('utf-8')):
            return dict(user)
        return None

def create_user(username, password, full_name, role, phone='', email='', company_code='fire_doors'):
    """Создание нового пользователя"""
    if company_code not in ('fire_doors', 'entrance_interior'):
        return False
    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO users (username, password_hash, full_name, role, phone, email)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (username, password_hash.decode('utf-8'), full_name, role, phone, email))
            user_id = cursor.lastrowid
            conn.commit()
            if not grant_user_company_membership(user_id, company_code, role):
                cursor.execute('DELETE FROM users WHERE id = ?', (user_id,))
                conn.commit()
                return False
            return True
        except sqlite3.IntegrityError:
            return False

def get_all_users():
    """Получить всех пользователей"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT id, username, full_name, role, phone, email, created_at, platform_admin FROM users')
        return [dict(row) for row in cursor.fetchall()]

def get_user_by_id(user_id):
    """Получить пользователя по ID"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT id, username, full_name, role, phone, email, created_at, platform_admin FROM users WHERE id = ?', (user_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

def update_user_role(user_id, role):
    """Обновить роль пользователя (admin, manager, production, director, head_sales)"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET role = ? WHERE id = ?', (role, user_id))
        cursor.execute('UPDATE user_company_memberships SET role_override = ? WHERE user_id = ?', (role, user_id))
        conn.commit()
        return True

def update_user_password(user_id, new_password):
    """Смена пароля пользователя"""
    password_hash = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt())
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET password_hash = ? WHERE id = ?', (password_hash.decode('utf-8'), user_id))
        conn.commit()
        return True

def delete_user(user_id):
    """Удаление пользователя (кроме системного администратора id=1)"""
    if user_id == 1:
        return False
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            DELETE FROM company_user_permission_overrides WHERE user_id = ?
        ''', (user_id,))
        cursor.execute('DELETE FROM user_company_memberships WHERE user_id = ?', (user_id,))
        cursor.execute('DELETE FROM users WHERE id = ?', (user_id,))
        conn.commit()
        return True

def update_user_contact(user_id, phone, email, full_name=None):
    """Обновить телефон/email (и опционально ФИО) пользователя (для подстановки в КП)"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if full_name is not None:
            cursor.execute('UPDATE users SET phone = ?, email = ?, full_name = ? WHERE id = ?',
                           (phone, email, full_name, user_id))
        else:
            cursor.execute('UPDATE users SET phone = ?, email = ? WHERE id = ?', (phone, email, user_id))
        conn.commit()

def save_calculation(user_id, calc_data):
    """Сохранение расчета"""
    _reject_entrance_interior_payload(calc_data)
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO calculations (
                user_id, door_type, door_subtype, width, height, panels,
                opening_type, opening_side, metal_thickness, metal_sheets,
                metal_weight, metal_cost, insulation_type, insulation_cost,
                hardware_cost, painting_cost, labor_cost, overhead_cost,
                total_cost, margin_percent, selling_price, profit, notes, params_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            user_id, calc_data['door_type'], calc_data.get('door_subtype'),
            calc_data['width'], calc_data['height'], calc_data['panels'],
            calc_data.get('opening_type'), calc_data.get('opening_side'),
            calc_data.get('metal_thickness'), calc_data.get('metal_sheets'),
            calc_data.get('metal_weight'), calc_data.get('metal_cost'),
            calc_data.get('insulation_type'), calc_data.get('insulation_cost'),
            calc_data.get('hardware_cost'), calc_data.get('painting_cost'),
            calc_data.get('labor_cost'), calc_data.get('overhead_cost'),
            calc_data['total_cost'], calc_data.get('margin_percent', 15),
            calc_data['selling_price'], calc_data.get('margin', 0),
            calc_data.get('notes'), json.dumps(calc_data, ensure_ascii=False)
        ))
        conn.commit()
        return cursor.lastrowid

def get_user_calculations(user_id, limit=50):
    """Получить расчеты пользователя"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT c.*, u.full_name as user_name
            FROM calculations c
            JOIN users u ON c.user_id = u.id
            WHERE c.user_id = ? AND c.company_code = ?
            ORDER BY c.calculation_date DESC
            LIMIT ?
        ''', (user_id, FIRE_COMPANY_CODE, limit))
        return [dict(row) for row in cursor.fetchall()]

def save_entrance_calculation(user_id, company_code, params, result, price_snapshot, notes=''):
    """Save a complete entrance-door calculation in its owning company scope."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO entrance_calculations (
                company_code, user_id, door_type, width, height, batch_qty,
                total_cost, selling_price, notes, params_json, result_json,
                price_snapshot_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            company_code, user_id, params.get('door_type', '2k'),
            params.get('width', 0), params.get('height', 0), params.get('batch_qty', 1),
            result.get('total_cost', 0), result.get('selling_price', 0), notes or '',
            json.dumps(params, ensure_ascii=False), json.dumps(result, ensure_ascii=False),
            json.dumps(price_snapshot, ensure_ascii=False),
        ))
        conn.commit()
        return cursor.lastrowid

def get_entrance_calculations(company_code, limit=100):
    """Return recent calculations for one company, with author display names."""
    safe_limit = max(1, min(int(limit), 500))
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT c.id, c.user_id, c.calculation_date, c.door_type, c.width,
                   c.height, c.batch_qty, c.total_cost, c.selling_price, c.notes,
                   u.full_name AS user_name
            FROM entrance_calculations c
            LEFT JOIN users u ON u.id = c.user_id
            WHERE c.company_code = ?
            ORDER BY c.calculation_date DESC, c.id DESC
            LIMIT ?
        ''', (company_code, safe_limit))
        return [dict(row) for row in cursor.fetchall()]

def get_entrance_calculation(calculation_id, company_code):
    """Get one complete calculation only inside its company scope."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT c.*, u.full_name AS user_name
            FROM entrance_calculations c
            LEFT JOIN users u ON u.id = c.user_id
            WHERE c.id = ? AND c.company_code = ?
        ''', (calculation_id, company_code))
        row = cursor.fetchone()
        if not row:
            return None
        result = dict(row)
        for key in ('params_json', 'result_json', 'price_snapshot_json'):
            try:
                result[key.removesuffix('_json')] = json.loads(result.pop(key) or '{}')
            except (TypeError, json.JSONDecodeError):
                result[key.removesuffix('_json')] = {}
        return result

def get_all_calculations(limit=100):
    """Получить все расчеты (для админа)"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT c.*, u.full_name as user_name
            FROM calculations c
            JOIN users u ON c.user_id = u.id
            WHERE c.company_code = ?
            ORDER BY c.calculation_date DESC
            LIMIT ?
        ''', (FIRE_COMPANY_CODE, limit))
        return [dict(row) for row in cursor.fetchall()]
    
# ============================================================================
# БАЗОВЫЕ ЦЕНЫ (настраиваемые из админки)
# ============================================================================

def init_base_prices():
    """Инициализация таблицы базовых цен при первом запуске"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # Таблица базовых цен
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS base_prices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_name TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                value REAL NOT NULL,
                unit TEXT,
                description TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        
        # Таблица нестандартной фурнитуры
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS custom_hardware (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL CHECK(category IN ('handle', 'lock', 'closer', 'other')),
                price REAL NOT NULL,
                currency TEXT DEFAULT 'RUB' CHECK(currency IN ('RUB', 'EUR', 'USD')),
                description TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER,
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')
        conn.commit()

        # Миграция: раньше currency допускал только RUB/EUR — расширяем CHECK до
        # RUB/EUR/USD (2026-08-04, единый справочник). SQLite не даёт менять CHECK
        # через ALTER TABLE — пересоздаём таблицу с переносом данных.
        row = cursor.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='custom_hardware'"
        ).fetchone()
        if row and 'USD' not in row['sql']:
            cursor.execute('ALTER TABLE custom_hardware RENAME TO custom_hardware_old')
            cursor.execute('''
                CREATE TABLE custom_hardware (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL CHECK(category IN ('handle', 'lock', 'closer', 'other')),
                    price REAL NOT NULL,
                    currency TEXT DEFAULT 'RUB' CHECK(currency IN ('RUB', 'EUR', 'USD')),
                    description TEXT,
                    is_active BOOLEAN DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    created_by INTEGER,
                    FOREIGN KEY (created_by) REFERENCES users(id)
                )
            ''')
            cursor.execute('''
                INSERT INTO custom_hardware
                    (id, name, category, price, currency, description, is_active, created_at, created_by)
                SELECT id, name, category, price, currency, description, is_active, created_at, created_by
                FROM custom_hardware_old
            ''')
            cursor.execute('DROP TABLE custom_hardware_old')
            conn.commit()

        # Таблица истории изменений цен
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_name TEXT NOT NULL,
                old_value REAL,
                new_value REAL,
                changed_by INTEGER,
                changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (changed_by) REFERENCES users(id)
            )
        ''')
        
        # Добавляем базовые цены по умолчанию (если их нет)
        default_prices = [
            ('metal_price', 'Цена металла х/к 08пс', 71.0, '₽/кг', '71 000 руб/т (ЦЕНЫ 26.10.2026)'),
            ('metal_galvanized_price', 'Цена металла оцинковка', 87.0, '₽/кг', '87 000 руб/т (ЦЕНЫ 26.10.2026)'),
            ('minplita_price', 'Цена минплиты 125пл', 10000.0, '₽/м³', '10 000 руб/м³ (ЦЕНЫ 26.10.2026)'),
            ('minplita_150_price', 'Цена минплиты 150пл', 11000.0, '₽/м³', '11 000 руб/м³ (ЦЕНЫ 26.10.2026)'),
            ('paint_price', 'Цена краски RAL 7035', 420.0, '₽/кг', '4.2 евро/кг по курсу ЦБ (ЦЕНЫ 26.10.2026)'),
            ('glue_price', 'Клей Макромер', 390.0, '₽/кг', '390 руб/кг (ЦЕНЫ 26.10.2026)'),
            ('hardware_base_kit', 'Базовый комплект фурнитуры', 540.0, '₽', 'Замок 230р + ручка 210р + цил 100р (ЦЕНЫ 26.10.2026)'),
            ('overhead', 'Накладные расходы', 2000.0, '₽', 'Аренда, освещение, зарплаты цеха'),
            ('margin_default', 'Маржа по умолчанию', 0.15, '%', '15%'),
            ('labor_default', 'Трудозатраты базовые', 1449.0, '₽', 'Базовые трудозатраты цеха'),
            ('eur_rate', 'Курс евро', 100.0, '₽/€', 'Курс для фурнитуры в евро'),
            ('usd_rate', 'Курс доллара', 90.0, '₽/$', 'Курс для фурнитуры в долларах'),
            ('additional_lock_price', 'Доп. замок', 0.0, '₽', 'Второй замок (доп. створка двупольной двери)'),
            ('standalone_cylinder_price', 'Цилиндр отдельно', 0.0, '₽', 'Цилиндр отдельно от базового комплекта'),
            ('anti_vandal_frame_price', 'Антивандальная рамка с ламелями', 0.0, '₽', 'Антивандальная рамка с ламелями'),

            # Замки (из ПРАЙС НОВЫЙ 29.10.2026)
            ('lock::doorlock_pp', 'Замок: Doorlock п/п (базовый)', 0.0, '₽', 'Базовый пожарный замок'),
            ('lock::apex_1900zn', 'Замок: Апекс 1900ZN п/п под раздельную ручку', 700.0, '₽', 'Апекс 1900ZN'),
            ('lock::doorlock_1769c', 'Замок: Doorlock 1769C под раздельную ручку', 700.0, '₽', 'Doorlock 1769C или аналоги'),
            ('lock::apex_30r', 'Замок: Апекс 30-R под ручку скобу', 700.0, '₽', 'Апекс 30-R'),
            ('lock::mettem_zkp2', 'Замок: кодовый Меттэм ЖКП2', 2000.0, '₽', 'Кодовый замок Меттэм'),
            ('lock::antipanik', 'Замок: Замок антипаника', 750.0, '₽', 'Замок под антипанику'),
            ('lock::mettem_zv4', 'Замок: Меттэм ЗВ4 713.0.0', 0.0, '₽', 'Меттэм ЗВ4'),
            ('lock::shield_lock', 'Замок: щитовой со скрытой ручкой', 0.0, '₽', 'По запросу'),

            # Ручки и антипаника (из ПРАЙС НОВЫЙ 29.10.2026)
            ('handle::doorlock_black', 'Ручка: черная на планке (базовая)', 0.0, '₽', 'Базовая ручка на планке'),
            ('handle::fire_gray_chrome', 'Ручка: пожарная (серая, хром)', 600.0, '₽', 'Пожарная ручка серая/хром'),
            ('handle::separate_black', 'Ручка: пожарная раздельная чёрная', 500.0, '₽', 'На круглой накладке'),
            ('handle::separate_chrome', 'Ручка: пожарная раздельная хром', 900.0, '₽', 'Раздельная хром'),
            ('handle::doorlock_chrome_no_cyl', 'Ручка: хром без отверстия под цилиндр', 900.0, '₽', 'Без отверстия под цилиндр'),
            ('handle::skoba_200', 'Ручка: скоба хром 200 мм', 1500.0, '₽', 'Ручка-скоба хром 200 мм'),
            ('handle::skoba_300', 'Ручка: скоба хром 300 мм', 1800.0, '₽', 'Ручка-скоба хром 300 мм'),
            ('handle::skoba_800', 'Ручка: скоба хром 800 мм', 5000.0, '₽', 'Ручка-скоба хром 800 мм'),
            ('handle::skoba_1000', 'Ручка: скоба хром 1000 мм', 6000.0, '₽', 'Ручка-скоба хром 1000 мм'),
            ('handle::antipanik_doorlock_1leaf', 'Ручка: штанга антипаника Doorlock (1 ств)', 13000.0, '₽', '130 евро по курсу'),
            ('handle::antipanik_doorlock_2leaf', 'Ручка: штанга антипаника Doorlock (2 ств)', 30000.0, '₽', '300 евро по курсу'),
            ('handle::antipanik_rod_1leaf', 'Ручка: штанга антипаника на раб. створку', 8000.0, '₽', 'Отечественная на 1 створку'),
            ('handle::antipanik_rod_2leaf', 'Ручка: штанга антипаника на обе створки', 12000.0, '₽', 'Отечественная на 2 створки'),
            ('handle::falling_handle', 'Ручка: падающая', 300.0, '₽', 'Ручка падающая'),
            ('handle::antipanik_rod', 'Ручка: штанга антипаника (архив)', 8000.0, '₽', 'Для совместимости'),

            # Цилиндры (из ПРАЙС НОВЫЙ 29.10.2026)
            ('cylinder::kl_kl_40_40', 'Цилиндр: 40/40 кл/кл (базовый)', 0.0, '₽', 'Базовый комплект'),
            ('cylinder::kl_vert_40_40', 'Цилиндр: 40/40 ключ/вертушка', 300.0, '₽', 'Ключ-вертушка 300 руб'),
            ('cylinder::kl_kl_45_45', 'Цилиндр: 45/45 кл/кл', 0.0, '₽', 'Нестандартный размер'),
            ('cylinder::no_cylinder', 'Цилиндр: без отверстия под цилиндр', 0.0, '₽', 'Без отверстия под цилиндр'),

            # Доводчики и фурнитура доп (из ПРАЙС НОВЫЙ 29.10.2026)
            ('closer::standard', 'Доводчик: дверной навесной', 2000.0, '₽', 'Доводчик дверной стандартный'),
            ('closer::recessed', 'Доводчик: врезной', 13500.0, '₽', 'Доводчик врезного типа'),
            ('closer::coordinator_fuaro', 'Координатор: Fuaro Dc-1002 inox', 3200.0, '₽', 'Координатор закрывания створок'),
            ('closer::auto_shpingalet', 'Шпингалеты: торцевые автоматические (2шт)', 6500.0, '₽', 'Автоматические торцевые шпингалеты'),
            ('closer::hidden_hinge', 'Петля: скрытая (только для ДТМ)', 3500.0, '₽', 'Скрытая петля за шт'),

            # Дополнительные решения (множественный выбор, ПРАЙС НОВЫЙ 29.10.2026)
            ('extra::prep_antipanic', 'Доп: Подготовка под систему антипаника', 1000.0, '₽', 'Закладные под антипанику'),
            ('extra::prep_domofon', 'Доп: Подготовка под домофон / эл.-магн. замок', 1000.0, '₽', 'Канал и усиление под домофон'),
            ('extra::prep_skud', 'Доп: Подготовка под СКУД / кабель-канал', 1000.0, '₽', 'Кабель-канал под СКУД'),
            ('extra::prep_recessed_closer', 'Доп: Подготовка под врезной доводчик', 1500.0, '₽', 'Фрезеровка и усиление под врезной доводчик'),
            ('extra::disassemblable_box', 'Доп: Разборная коробка (болтовое соединение)', 3000.0, '₽', 'Болтовое соединение коробки'),
            ('extra::padlock_ears', 'Доп: Уши под навесной замок', 200.0, '₽', 'Приварные уши под замок'),
            ('extra::grounding_bolt', 'Доп: Болт под заземление', 200.0, '₽', 'Болт заземления'),
            ('extra::extended_box_1p', 'Доп: Расширенная коробка (1-польная)', 500.0, '₽', 'Расширенная коробка 1-створчатая'),
            ('extra::extended_box_2p', 'Доп: Расширенная коробка (2-польная)', 1000.0, '₽', 'Расширенная коробка 2-створчатая'),
            ('extra::extra_seal_contour', 'Доп: Дополнительный контур уплотнения', 0.0, '₽', 'Входит в базовую комплектацию завода'),
            ('extra::oversize_packaging', 'Доп: Упаковка негабаритных конструкций', 500.0, '₽', 'Негабаритная упаковка'),
            ('extra::stretch_wrap_1p', 'Доп: Стретч-пленка (1-створчатая)', 200.0, '₽', 'Обертывание полотна в стретч'),
            ('extra::stretch_wrap_2p', 'Доп: Стретч-пленка (2-створчатая)', 400.0, '₽', 'Обертывание полотна в стретч 2п'),

            # Пороги (из ПРАЙС НОВЫЙ 29.10.2026)
            ('threshold::auto_1leaf', 'Порог: авто выпадающий 1 ств.', 1400.0, '₽', 'На рабочую створку'),
            ('threshold::auto_2leaf', 'Порог: авто выпадающий 2 ств.', 1400.0, '₽', 'На доп. створку'),
            ('threshold::auto_gate', 'Порог: авто выпадающий ворота', 5000.0, '₽', 'На обе створки ворот'),
            ('threshold::prep_1p', 'Порог: подготовка 1-пол.', 300.0, '₽', 'Подготовка под выпадающий порог 1п'),
            ('threshold::prep_2p', 'Порог: подготовка 2-пол.', 600.0, '₽', 'Подготовка под выпадающий порог 2п'),
        ]
        
        for key, name, value, unit, desc in default_prices:
            cursor.execute('''
                INSERT OR IGNORE INTO base_prices (key_name, display_name, value, unit, description)
                VALUES (?, ?, ?, ?, ?)
            ''', (key, name, value, unit, desc))

        # Миграция цен на 26.10.2026 и 29.10.2026
        # Обновляем старые захардкоженные цены в базе
        updates_oct_2026 = {
            'metal_price': (71.0, '71 000 руб/т (ЦЕНЫ 26.10.2026)'),
            'minplita_price': (10000.0, '10 000 руб/м³ 125пл (ЦЕНЫ 26.10.2026)'),
            'paint_price': (420.0, '4.2 евро/кг по курсу ЦБ (ЦЕНЫ 26.10.2026)'),
            'glue_price': (390.0, '390 руб/кг (ЦЕНЫ 26.10.2026)'),
            'hardware_base_kit': (540.0, 'Базовый комплект фурнитуры (ЦЕНЫ 26.10.2026)'),
            'cylinder::kl_vert_40_40': (300.0, 'Ключ-вертушка 300 руб (ПРАЙС 29.10.2026)'),
        }
        for u_key, (u_val, u_desc) in updates_oct_2026.items():
            cursor.execute('''
                UPDATE base_prices
                SET value = ?, description = ?, updated_at = CURRENT_TIMESTAMP
                WHERE key_name = ? AND (value != ? OR description != ?)
            ''', (u_val, u_desc, u_key, u_val, u_desc))
        
        conn.commit()


def get_base_price_value(key_name):
    """Получить значение базовой цены по ключу"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT value FROM base_prices WHERE key_name = ?', (key_name,))
        result = cursor.fetchone()
        return result['value'] if result else None


def get_integration_setting(key_name, company_code=FIRE_COMPANY_CODE):
    """Значение общей настройки интеграции (секрет вебхука Bitrix, STAGE_ID, таймстамп
    последней синхронизации и т.п.) — None, если ключ ещё не сохранён."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT value FROM integration_settings WHERE key_name = ? AND company_code = ?', (key_name, company_code))
        result = cursor.fetchone()
        return result['value'] if result else None


def set_integration_setting(key_name, value, user_id=None, company_code=FIRE_COMPANY_CODE):
    """Сохраняет настройку интеграции внутри компании (upsert по company/key)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO integration_settings (key_name, value, updated_by, company_code)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(company_code, key_name) DO UPDATE SET
                value = excluded.value, updated_at = CURRENT_TIMESTAMP, updated_by = excluded.updated_by,
                company_code = excluded.company_code
        ''', (key_name, value, user_id, company_code))
        conn.commit()


def convert_to_rub(value, currency):
    """Конвертировать значение в рубли по текущему курсу (eur_rate/usd_rate из
    base_prices). currency='RUB' — без изменений. Используется при синхронизации
    вручную добавленных позиций справочника (custom_hardware/custom_metal_hardware)
    в живые опции калькуляторов — конвертация происходит один раз при синхронизации,
    дальше расчёт работает с уже рублёвым числом."""
    if currency == 'RUB' or not currency:
        return value
    rate_key = 'eur_rate' if currency == 'EUR' else 'usd_rate'
    rate = get_base_price_value(rate_key) or 1
    return value * rate


def get_all_base_prices():
    """Получить все базовые цены"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM base_prices ORDER BY id')
        return [dict(row) for row in cursor.fetchall()]


def update_base_price(key_name, new_value, user_id, display_name=None, unit=None, description=None):
    """Обновить базовую цену с записью в историю (upsert)"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # Получаем старое значение
        cursor.execute('SELECT value FROM base_prices WHERE key_name = ?', (key_name,))
        old = cursor.fetchone()
        old_value = old['value'] if old else None
        
        if old is None:
            cursor.execute('''
                INSERT INTO base_prices (key_name, display_name, value, unit, description, updated_by)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (key_name, display_name or key_name, new_value, unit or '₽', description or '', user_id))
        else:
            # Обновляем
            cursor.execute('''
                UPDATE base_prices 
                SET value = ?, updated_at = CURRENT_TIMESTAMP, updated_by = ?
                WHERE key_name = ?
            ''', (new_value, user_id, key_name))
        
        # Записываем в историю
        cursor.execute('''
            INSERT INTO price_history (key_name, old_value, new_value, changed_by)
            VALUES (?, ?, ?, ?)
        ''', (key_name, old_value, new_value, user_id))
        
        conn.commit()
        
        conn.commit()


# ============================================================================
# НЕСТАНДАРТНАЯ ФУРНИТУРА
# ============================================================================

def get_custom_hardware():
    """Получить всю нестандартную фурнитуру"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM custom_hardware 
            WHERE is_active = 1 
            ORDER BY category, name
        ''')
        return [dict(row) for row in cursor.fetchall()]


def add_custom_hardware(name, category, price, currency, description, user_id):
    """Добавить нестандартную фурнитуру"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO custom_hardware (name, category, price, currency, description, created_by)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (name, category, price, currency, description, user_id))
        conn.commit()
        return cursor.lastrowid


def update_custom_hardware(hw_id, name, category, price, currency, description):
    """Обновить нестандартную фурнитуру"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE custom_hardware 
            SET name = ?, category = ?, price = ?, currency = ?, description = ?
            WHERE id = ?
        ''', (name, category, price, currency, description, hw_id))
        conn.commit()


def delete_custom_hardware(hw_id):
    """Удалить нестандартную фурнитуру (мягкое удаление)"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE custom_hardware SET is_active = 0 WHERE id = ?', (hw_id,))
        conn.commit()


# ============================================================================
# ВХОДНЫЕ (МЕТАЛЛИЧЕСКИЕ) ДВЕРИ — переопределение ЛЮБОЙ цены из
# metal_door_calculator.py (сталь/МДФ/плёнка/фурнитура/трудозатраты) + отдельный
# постоянный каталог нестандартной фурнитуры. См. metal_door_calculator.py —
# get_price_registry()/apply_price_overrides()/sync_custom_hardware().
# Добавлено 2026-07-21 по запросу пользователя.
# ============================================================================

def init_metal_prices():
    """Таблицы для редактируемых цен входных дверей — отдельные от base_prices/
    custom_hardware (те — для ПП-калькулятора, своя независимая схема)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS metal_price_overrides (
                key TEXT PRIMARY KEY,
                value REAL NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS metal_price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL,
                old_value REAL,
                new_value REAL,
                changed_by INTEGER,
                changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (changed_by) REFERENCES users(id)
            )
        ''')
        # Полный список категорий когда-либо существовавших (включая устаревшую
        # 'suvald_plates', объединённую в 'armor_plate' 2026-07-23 — оставлена в
        # CHECK ради обратной совместимости со старыми строками, просто больше не
        # предлагается в UI) + новые 2026-07-27 (cylinder_mechanism — выбираемый
        # цилиндровый механизм; armor_only/decor_plate — броня/накладка раздельно
        # по сторонам двери).
        ALL_HW_CATEGORIES = ("'handle', 'turn_knob', 'armor_plate', 'suvald_plates', 'bolt', "
                             "'lock_cylinder', 'lock_suvald', 'other', 'cylinder_mechanism', "
                             "'armor_only', 'decor_plate'")
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS custom_metal_hardware (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL CHECK(category IN ({ALL_HW_CATEGORIES})),
                price REAL NOT NULL,
                currency TEXT DEFAULT 'RUB' CHECK(currency IN ('RUB', 'EUR', 'USD')),
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER,
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')
        conn.commit()

        # Миграция: добавили колонку currency (2026-08-04, единый справочник) —
        # раньше цена входной фурнитуры всегда была в ₽. Существующие строки
        # получают currency='RUB' (значение по умолчанию столбца), сама цена не
        # меняется.
        existing_cols = {c['name'] for c in cursor.execute('PRAGMA table_info(custom_metal_hardware)')}
        if 'currency' not in existing_cols:
            cursor.execute("ALTER TABLE custom_metal_hardware ADD COLUMN currency TEXT DEFAULT 'RUB'")
            conn.commit()

        # Миграция: расширили допустимые категории — SQLite не даёт менять CHECK
        # через ALTER TABLE, пересоздаём таблицу с переносом данных, если старая
        # схема ещё не содержит самую свежую категорию (добавлено 2026-07-22,
        # расширено 2026-07-28 при добавлении cylinder_mechanism/armor_only/
        # decor_plate — та же миграция, просто перепроверяется на каждую новую
        # категорию, чтобы старые базы догонялись поэтапно).
        for marker_category in ('lock_cylinder', 'cylinder_mechanism'):
            row = cursor.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='custom_metal_hardware'"
            ).fetchone()
            if row and marker_category not in row['sql']:
                cursor.execute('ALTER TABLE custom_metal_hardware RENAME TO custom_metal_hardware_old')
                cursor.execute(f'''
                    CREATE TABLE custom_metal_hardware (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        category TEXT NOT NULL CHECK(category IN ({ALL_HW_CATEGORIES})),
                        price REAL NOT NULL,
                        is_active BOOLEAN DEFAULT 1,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        created_by INTEGER,
                        FOREIGN KEY (created_by) REFERENCES users(id)
                    )
                ''')
                cursor.execute('''
                    INSERT INTO custom_metal_hardware
                        (id, name, category, price, is_active, created_at, created_by)
                    SELECT id, name, category, price, is_active, created_at, created_by
                    FROM custom_metal_hardware_old
                ''')
                cursor.execute('DROP TABLE custom_metal_hardware_old')
                conn.commit()


def get_metal_price_overrides(company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Все переопределения цен входных дверей — {key: value}."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT key, value FROM metal_price_overrides WHERE company_code = ?', (company_code,))
        return {row['key']: row['value'] for row in cursor.fetchall()}


def set_metal_price_override(key, value, old_value, user_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Установить/обновить переопределение одной цены, с записью в историю."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO metal_price_overrides (key, value, updated_by, company_code)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(company_code, key) DO UPDATE SET value = excluded.value,
                updated_at = CURRENT_TIMESTAMP, updated_by = excluded.updated_by
        ''', (key, value, user_id, company_code))
        cursor.execute('''
            INSERT INTO metal_price_history (key, old_value, new_value, changed_by, company_code)
            VALUES (?, ?, ?, ?, ?)
        ''', (key, old_value, value, user_id, company_code))
        conn.commit()


def reset_metal_price_override(key, company_code=ENTRANCE_INTERIOR_COMPANY_CODE, old_value=None, new_value=None, user_id=None):
    """Убрать переопределение — цена возвращается к значению по умолчанию из кода."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if user_id is not None:
            cursor.execute('''
                INSERT INTO metal_price_history (key, old_value, new_value, changed_by, company_code)
                VALUES (?, ?, ?, ?, ?)
            ''', (key, old_value, new_value, user_id, company_code))
        cursor.execute('DELETE FROM metal_price_overrides WHERE key = ? AND company_code = ?', (key, company_code))
        conn.commit()


def get_metal_price_history(limit=100, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT h.*, u.full_name AS changed_by_name
            FROM metal_price_history h
            LEFT JOIN users u ON h.changed_by = u.id
            WHERE h.company_code = ? ORDER BY h.changed_at DESC LIMIT ?
        ''', (company_code, limit))
        return [dict(row) for row in cursor.fetchall()]


# ============================================================================
# МЕЖКОМНАТНЫЕ ДВЕРИ — переопределение ЛЮБОЙ цены из interior_material_cost.py
# (МДФ/плёнка/стекло/фурнитура/трудозатраты). 1:1 копия схемы/паттерна
# metal_price_overrides/metal_price_history выше. См.
# interior_material_cost.py — get_price_registry()/apply_price_overrides().
# Добавлено 2026-07-31 по запросу пользователя.
# ============================================================================

def init_interior_prices():
    """Таблицы для редактируемых цен межкомнатных дверей."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS interior_price_overrides (
                key TEXT PRIMARY KEY,
                value REAL NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS interior_price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL,
                old_value REAL,
                new_value REAL,
                changed_by INTEGER,
                changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (changed_by) REFERENCES users(id)
            )
        ''')
        conn.commit()


def get_interior_price_overrides(company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Все переопределения цен межкомнатных дверей — {key: value}."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT key, value FROM interior_price_overrides WHERE company_code = ?', (company_code,))
        return {row['key']: row['value'] for row in cursor.fetchall()}


def set_interior_price_override(key, value, old_value, user_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Установить/обновить переопределение одной цены, с записью в историю."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO interior_price_overrides (key, value, updated_by, company_code)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(company_code, key) DO UPDATE SET value = excluded.value,
                updated_at = CURRENT_TIMESTAMP, updated_by = excluded.updated_by
        ''', (key, value, user_id, company_code))
        cursor.execute('''
            INSERT INTO interior_price_history (key, old_value, new_value, changed_by, company_code)
            VALUES (?, ?, ?, ?, ?)
        ''', (key, old_value, value, user_id, company_code))
        conn.commit()


def reset_interior_price_override(key, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Убрать переопределение — цена возвращается к значению по умолчанию из кода."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM interior_price_overrides WHERE key = ? AND company_code = ?', (key, company_code))
        conn.commit()


def get_interior_price_history(limit=100, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT h.*, u.full_name AS changed_by_name
            FROM interior_price_history h
            LEFT JOIN users u ON h.changed_by = u.id
            WHERE h.company_code = ? ORDER BY h.changed_at DESC LIMIT ?
        ''', (company_code, limit))
        return [dict(row) for row in cursor.fetchall()]


# ============================================================================
# МЕЖКОМНАТНЫЕ ДВЕРИ — КАТАЛОГ (реальные продажные цены из
# interior_door_calculator.py: DOOR_SERIES/TRIM_*/SIZE_BRACKET_SETS/Ajax-
# фурнитура). Отдельная от interior_price_overrides/interior_price_history
# ВЫШЕ — те принадлежат interior_material_cost.py's справочному BOM-регистру
# (себестоимость, не влияет на цену клиенту); здесь — реальные продажные
# цены, отдельный keyspace, чтобы не путать. 1:1 копия той же схемы. См.
# interior_door_calculator.py — get_price_registry()/apply_price_overrides().
# Добавлено 2026-08-04 по запросу пользователя.
# ============================================================================

def init_interior_catalog_prices():
    """Таблицы для редактируемых продажных цен каталога межкомнатных дверей."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS interior_catalog_overrides (
                key TEXT PRIMARY KEY,
                value REAL NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS interior_catalog_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL,
                old_value REAL,
                new_value REAL,
                changed_by INTEGER,
                changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (changed_by) REFERENCES users(id)
            )
        ''')
        conn.commit()


def get_interior_catalog_overrides(company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Все переопределения продажных цен каталога межкомнатки — {key: value}."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT key, value FROM interior_catalog_overrides WHERE company_code = ?', (company_code,))
        return {row['key']: row['value'] for row in cursor.fetchall()}


def set_interior_catalog_override(key, value, old_value, user_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Установить/обновить переопределение одной цены, с записью в историю."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO interior_catalog_overrides (key, value, updated_by, company_code)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(company_code, key) DO UPDATE SET value = excluded.value,
                updated_at = CURRENT_TIMESTAMP, updated_by = excluded.updated_by
        ''', (key, value, user_id, company_code))
        cursor.execute('''
            INSERT INTO interior_catalog_history (key, old_value, new_value, changed_by, company_code)
            VALUES (?, ?, ?, ?, ?)
        ''', (key, old_value, value, user_id, company_code))
        conn.commit()


def reset_interior_catalog_override(key, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Убрать переопределение — цена возвращается к значению по умолчанию из кода."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM interior_catalog_overrides WHERE key = ? AND company_code = ?', (key, company_code))
        conn.commit()


def get_interior_catalog_history(limit=100, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT h.*, u.full_name AS changed_by_name
            FROM interior_catalog_history h
            LEFT JOIN users u ON h.changed_by = u.id
            WHERE h.company_code = ? ORDER BY h.changed_at DESC LIMIT ?
        ''', (company_code, limit))
        return [dict(row) for row in cursor.fetchall()]


# ============================================================================
# ПЕРЕИМЕНОВАНИЕ ВСТРОЕННЫХ ПОЗИЦИЙ СПРАВОЧНИКА (не цена — название) — одна
# ОБЩАЯ таблица на все системы (а не по копии на каждую, как у цен) — ключ
# составной 'система::ключ_реестра', т.к. renaming — существенно более редкая
# операция, чем правка цены, отдельный keyspace на систему избыточен. Только
# для реестровых позиций, где название реально ВХОДИТ в структуру данных,
# читаемую калькулятором/выпадающими списками (см. app.py RENAMABLE_KINDS) —
# у голых чисел (цена материала и т.п.) переименовывать нечего, там название
# просто подпись в админке, не часть расчёта. Добавлено 2026-08-04 по запросу
# пользователя («в т.ч. у стандартной [фурнитуры] возможность менять
# название»). Без истории — рефакторинг названия менее критичен для аудита,
# чем цена; можно добавить позже, если понадобится.
# ============================================================================

def init_label_overrides():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS label_overrides (
                key TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        conn.commit()


def _label_company_code(system, company_code=None):
    if company_code:
        return company_code
    return FIRE_COMPANY_CODE if system == 'naryad_cells' else ENTRANCE_INTERIOR_COMPANY_CODE


def get_label_overrides(system, company_code=None):
    """Все переименования для одной системы ('входные'/'межкомнатка-каталог'/...)
    — {ключ_реестра: новое_название} (без префикса системы в ключах)."""
    prefix = f"{system}::"
    owner = _label_company_code(system, company_code)
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT key, label FROM label_overrides WHERE key LIKE ? AND company_code = ?', (prefix + '%', owner))
        return {row['key'][len(prefix):]: row['label'] for row in cursor.fetchall()}


def set_label_override(system, key, label, user_id, company_code=None):
    full_key = f"{system}::{key}"
    owner = _label_company_code(system, company_code)
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO label_overrides (key, label, updated_by, company_code)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET label = excluded.label,
                updated_at = CURRENT_TIMESTAMP, updated_by = excluded.updated_by
        ''', (full_key, label, user_id, owner))
        conn.commit()


def reset_label_override(system, key, company_code=None):
    owner = _label_company_code(system, company_code)
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM label_overrides WHERE key = ? AND company_code = ?', (f"{system}::{key}", owner))
        conn.commit()


# ============================================================================
# РЕДАКТОР ШАБЛОНА НАРЯДА — 2026-10-29, решение пользователя: вместо того,
# чтобы каждый раз просить поправить хардкод-ссылки на ячейки в
# naryad_generator.py, админ сам настраивает, какая переменная (из
# naryad_generator.VARIABLE_CATALOG) идёт в какую ячейку, добавляет новые
# строки внутрь существующих блоков наряда, и привязывает 2 плавающие
# картинки (сторона открывания/схема полотна) к ячейке с автоцентровкой.
# Все 3 таблицы читает/применяет naryad_generator.generate_naryad_excel —
# пустые таблицы = поведение наряда не меняется (нулевой риск по умолчанию).
# ============================================================================

def init_naryad_template():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS naryad_template_rows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                after_row INTEGER NOT NULL,
                count INTEGER NOT NULL DEFAULT 1,
                copy_style_from_row INTEGER,
                label TEXT,
                cells_json TEXT DEFAULT '[]',
                sort_order INTEGER DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS naryad_template_bindings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cell_ref TEXT NOT NULL,
                variable_key TEXT NOT NULL,
                prefix TEXT DEFAULT '',
                suffix TEXT DEFAULT '',
                active INTEGER DEFAULT 1,
                sort_order INTEGER DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS naryad_template_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                image_key TEXT NOT NULL UNIQUE,
                cell_ref TEXT,
                active INTEGER DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS door_scheme_offsets (
                context_key TEXT PRIMARY KEY,
                offsets_json TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        conn.commit()


def get_naryad_template_rows():
    """cells (список {'col','variable_key','prefix','suffix'}) — что писать в
    НОВУЮ строку сразу при вставке (решение по итогам теста 2026-10-29: ссылки
    на ещё не существующие в оригинальном шаблоне строки нельзя транслировать
    тем же способом, что и ссылки на существующие ячейки — поэтому содержимое
    новой строки настраивается здесь же, одним действием, а не отдельной
    привязкой по номеру строки)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM naryad_template_rows ORDER BY after_row, sort_order, id')
        rows = [dict(r) for r in cursor.fetchall()]
    for r in rows:
        try:
            r['cells'] = json.loads(r.get('cells_json') or '[]')
        except (ValueError, TypeError):
            r['cells'] = []
    return rows


def add_naryad_template_row(after_row, count, copy_style_from_row, label, cells, user_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO naryad_template_rows (after_row, count, copy_style_from_row, label, cells_json, updated_by)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (after_row, count, copy_style_from_row, label, json.dumps(cells or [], ensure_ascii=False), user_id))
        conn.commit()
        return cursor.lastrowid


def delete_naryad_template_row(row_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM naryad_template_rows WHERE id = ?', (row_id,))
        conn.commit()


def get_naryad_template_bindings(active_only=False):
    """cell_ref — ссылка в терминах ОРИГИНАЛЬНОГО (до вставок строк) шаблона,
    т.е. то, что видно, если открыть сам файл Шаблоны/Наряд заказ новый.xlsx
    напрямую. Годится для ЛЮБОЙ существующей там ячейки (можно и
    переопределить то, что уже пишет код). Для содержимого НОВЫХ строк (их в
    оригинальном шаблоне ещё нет) используется cells_json в
    naryad_template_rows, не эта таблица — см. его docstring."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        q = 'SELECT * FROM naryad_template_bindings'
        if active_only:
            q += ' WHERE active = 1'
        q += ' ORDER BY sort_order, id'
        cursor.execute(q)
        return [dict(r) for r in cursor.fetchall()]


def add_naryad_template_binding(cell_ref, variable_key, prefix, suffix, user_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO naryad_template_bindings (cell_ref, variable_key, prefix, suffix, updated_by)
            VALUES (?, ?, ?, ?, ?)
        ''', (cell_ref.strip().upper(), variable_key, prefix or '', suffix or '', user_id))
        conn.commit()
        return cursor.lastrowid


def set_naryad_template_binding_for_cell(cell_ref, variable_key, user_id):
    """Идемпотентная версия add_naryad_template_binding для таблицы «Макет
    наряда» (app.py) — та таблица сохраняется ЦЕЛИКОМ при каждом клике
    «Сохранить», обычный add_naryad_template_binding плодил бы дубликаты
    при повторном сохранении одного и того же поля. Удаляет существующие
    привязки на эту ячейку и вставляет новую (если variable_key задан —
    None/'' просто снимает привязку, ничего не вставляя)."""
    cell_ref = cell_ref.strip().upper()
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM naryad_template_bindings WHERE cell_ref = ?', (cell_ref,))
        if variable_key:
            cursor.execute('''
                INSERT INTO naryad_template_bindings (cell_ref, variable_key, prefix, suffix, updated_by)
                VALUES (?, ?, '', '', ?)
            ''', (cell_ref, variable_key, user_id))
        conn.commit()


def set_naryad_template_binding_active(binding_id, active):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE naryad_template_bindings SET active = ? WHERE id = ?',
                       (1 if active else 0, binding_id))
        conn.commit()


def delete_naryad_template_binding(binding_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM naryad_template_bindings WHERE id = ?', (binding_id,))
        conn.commit()


def get_naryad_template_images():
    """{'opening_scheme': {...}|None, 'leaf_scheme': {...}|None} — None, если привязка не настроена."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM naryad_template_images')
        rows = {r['image_key']: dict(r) for r in cursor.fetchall()}
    return rows


def set_naryad_template_image(image_key, cell_ref, active, user_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO naryad_template_images (image_key, cell_ref, active, updated_by)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(image_key) DO UPDATE SET cell_ref = excluded.cell_ref,
                active = excluded.active, updated_at = CURRENT_TIMESTAMP, updated_by = excluded.updated_by
        ''', (image_key, (cell_ref or '').strip().upper(), 1 if active else 0, user_id))
        conn.commit()


def get_door_scheme_offsets(context_key):
    """Ручные коррекции блоков схемы полотна ({key: {'dx':мм,'dy':мм}}) для
    конкретной двери (context_key — произвольная строка вида 'kp_item:42' /
    'order_item:17', задаётся вызывающей стороной) — {} если ещё не
    сохранялись. Раньше это жило только в st.session_state (терялось при
    перезагрузке страницы/новой сессии) — теперь привязано к конкретной
    двери и переживает перезагрузку."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT offsets_json FROM door_scheme_offsets WHERE context_key = ?', (context_key,))
        row = cursor.fetchone()
    if not row:
        return {}
    try:
        return json.loads(row['offsets_json'] or '{}')
    except (ValueError, TypeError):
        return {}


def set_door_scheme_offsets(context_key, offsets, user_id):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO door_scheme_offsets (context_key, offsets_json, updated_by)
            VALUES (?, ?, ?)
            ON CONFLICT(context_key) DO UPDATE SET offsets_json = excluded.offsets_json,
                updated_at = CURRENT_TIMESTAMP, updated_by = excluded.updated_by
        ''', (context_key, json.dumps(offsets or {}, ensure_ascii=False), user_id))
        conn.commit()


# ============================================================================
# НЕСТАНДАРТНАЯ ФУРНИТУРА МЕЖКОМНАТНЫХ ДВЕРЕЙ — 1:1 копия схемы custom_hardware
# (ПП) с полем description. В отличие от входных/ПП, куда custom-позиция
# встраивается ключом 'custom_<id>' в конкретный OPTIONS-словарь (ручка/цилиндр/
# broня и т.п.), у межкомнатки нет структуры «выбор одного из N» для доп.
# фурнитуры — единственная категория (Ajax: ограничитель/петля/ручка/защёлка)
# уже даёт готовую единицу «по умолчанию», а остальное добавляется как
# произвольная доп. позиция через уже существующий общий блок
# _render_custom_extras() (app.py) — тот же UI, что и «Доп. позиции» у ПП/
# входных, только каталог теперь постоянный и админ-редактируемый, а не
# одноразовый ручной ввод. Добавлено 2026-08-04 по запросу пользователя
# («во всех дверях должна быть возможность добавлять фурнитуру»).
# ============================================================================

def init_custom_interior_hardware():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS custom_interior_hardware (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL CHECK(category IN ('stopper', 'hinge', 'handle', 'latch', 'other')),
                price REAL NOT NULL,
                currency TEXT DEFAULT 'RUB' CHECK(currency IN ('RUB', 'EUR', 'USD')),
                description TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by INTEGER,
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')
        conn.commit()


def get_custom_interior_hardware(company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Получить всю нестандартную фурнитуру межкомнатных дверей."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM custom_interior_hardware
            WHERE is_active = 1 AND company_code = ?
            ORDER BY category, name
        ''', (company_code,))
        return [dict(row) for row in cursor.fetchall()]


def add_custom_interior_hardware(name, category, price, currency, description, user_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO custom_interior_hardware (name, category, price, currency, description, created_by, company_code)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (name, category, price, currency, description, user_id, company_code))
        conn.commit()
        return cursor.lastrowid


def update_custom_interior_hardware(hw_id, name, category, price, currency, description, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE custom_interior_hardware
            SET name = ?, category = ?, price = ?, currency = ?, description = ?
            WHERE id = ? AND company_code = ?
        ''', (name, category, price, currency, description, hw_id, company_code))
        conn.commit()


def delete_custom_interior_hardware(hw_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Удалить нестандартную фурнитуру межкомнатных дверей (мягкое удаление)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE custom_interior_hardware SET is_active = 0 WHERE id = ? AND company_code = ?', (hw_id, company_code))
        conn.commit()


# ============================================================================
# ОБЩИЕ МАТЕРИАЛЫ (сейчас — только МДФ стандартной плотности, единственный
# материал, реально совпадающий между входными и межкомнатными дверями, см.
# память проекта 2026-08-03). 1:1 копия схемы metal_price_overrides/
# metal_price_history выше. Ключи — 'mdf_6'/'mdf_8'/'mdf_10'/'mdf_12'/'mdf_16'/
# '/mdf_22' (только толщины, реально существующие в обычном МДФ входных —
# 19/28мм остаются только межкомнатскими). Значение — ₽/м² (конвенция
# межкомнатки — она стала канонической, входные пересчитывают в цену за лист
# сами, см. metal_door_calculator.MDF_STANDARD/MDF_SHEET_AREA_M2).
# Добавлено 2026-08-03 по запросу пользователя.
# ============================================================================

def init_shared_material_prices():
    """Таблицы для общих (входные+межкомнатка) материальных цен."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shared_material_overrides (
                key TEXT PRIMARY KEY,
                value REAL NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shared_material_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL,
                old_value REAL,
                new_value REAL,
                changed_by INTEGER,
                changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (changed_by) REFERENCES users(id)
            )
        ''')
        conn.commit()


def get_shared_material_overrides(company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Все переопределения общих материальных цен — {key: value}."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT key, value FROM shared_material_overrides WHERE company_code = ?', (company_code,))
        return {row['key']: row['value'] for row in cursor.fetchall()}


def set_shared_material_override(key, value, old_value, user_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Установить/обновить переопределение одной общей цены, с записью в историю."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO shared_material_overrides (key, value, updated_by, company_code)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(company_code, key) DO UPDATE SET value = excluded.value,
                updated_at = CURRENT_TIMESTAMP, updated_by = excluded.updated_by
        ''', (key, value, user_id, company_code))
        cursor.execute('''
            INSERT INTO shared_material_history (key, old_value, new_value, changed_by, company_code)
            VALUES (?, ?, ?, ?, ?)
        ''', (key, old_value, value, user_id, company_code))
        conn.commit()


def reset_shared_material_override(key, company_code=ENTRANCE_INTERIOR_COMPANY_CODE, old_value=None, new_value=None, user_id=None):
    """Убрать переопределение — цена возвращается к значению по умолчанию из кода."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if user_id is not None:
            cursor.execute('''
                INSERT INTO shared_material_history (key, old_value, new_value, changed_by, company_code)
                VALUES (?, ?, ?, ?, ?)
            ''', (key, old_value, new_value, user_id, company_code))
        cursor.execute('DELETE FROM shared_material_overrides WHERE key = ? AND company_code = ?', (key, company_code))
        conn.commit()


def get_shared_material_history(limit=100, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT h.*, u.full_name AS changed_by_name
            FROM shared_material_history h
            LEFT JOIN users u ON h.changed_by = u.id
            WHERE h.company_code = ? ORDER BY h.changed_at DESC LIMIT ?
        ''', (company_code, limit))
        return [dict(row) for row in cursor.fetchall()]


# ============================================================================
# МЕЖКОМНАТНЫЕ ДВЕРИ — переопределение ГЕОМЕТРИИ/ФОРМУЛ отдельных деталей (не
# только цены материалов, см. блок выше) — ПИЛОТ на 3 моделях (m1/mg22/s4, см.
# interior_material_cost.py RECIPE_OVERRIDE_SUPPORTED_MODELS/RECIPE_EDITABLE_FIELDS/
# _apply_override()). Один override — одно числовое поле (kwarg) одного
# конкретного part_id одной модели (напр. m1.filenka_main.mdf_price). Полный
# раскат на оставшиеся модели — отдельная задача, НЕ часть пилота.
# Добавлено 2026-07-31 по запросу пользователя.
# ============================================================================

def init_interior_recipe_overrides():
    """Таблица для переопределений геометрии/формул деталей межкомнатных дверей."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS interior_recipe_overrides (
                model_id TEXT NOT NULL,
                part_id TEXT NOT NULL,
                field_name TEXT NOT NULL,
                field_value REAL NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by INTEGER,
                PRIMARY KEY (model_id, part_id, field_name),
                FOREIGN KEY (updated_by) REFERENCES users(id)
            )
        ''')
        conn.commit()


def get_recipe_overrides(model_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Все переопределения геометрии одной модели — {part_id: {field_name: value}}."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT part_id, field_name, field_value FROM interior_recipe_overrides
            WHERE model_id = ? AND company_code = ?
        ''', (model_id, company_code))
        result = {}
        for row in cursor.fetchall():
            result.setdefault(row['part_id'], {})[row['field_name']] = row['field_value']
        return result


def set_recipe_override(model_id, part_id, field_name, value, user_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Установить/обновить переопределение одного поля одной детали."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO interior_recipe_overrides (model_id, part_id, field_name, field_value, updated_by, company_code)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(model_id, part_id, field_name) DO UPDATE SET
                field_value = excluded.field_value, updated_at = CURRENT_TIMESTAMP,
                updated_by = excluded.updated_by
        ''', (model_id, part_id, field_name, value, user_id, company_code))
        conn.commit()


def reset_recipe_override(model_id, part_id, field_name, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Убрать переопределение одного поля — возвращается к формуле из кода."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            DELETE FROM interior_recipe_overrides WHERE model_id = ? AND part_id = ? AND field_name = ? AND company_code = ?
        ''', (model_id, part_id, field_name, company_code))
        conn.commit()


def get_custom_metal_hardware(category=None, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    """Активная нестандартная фурнитура для входных дверей (постоянный каталог)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if category:
            cursor.execute('''
                SELECT * FROM custom_metal_hardware WHERE is_active = 1 AND category = ? AND company_code = ?
                ORDER BY name
            ''', (category, company_code))
        else:
            cursor.execute('''
                SELECT * FROM custom_metal_hardware WHERE is_active = 1 AND company_code = ? ORDER BY category, name
            ''', (company_code,))
        return [dict(row) for row in cursor.fetchall()]


def add_custom_metal_hardware(name, category, price, user_id, currency='RUB', company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO custom_metal_hardware (name, category, price, currency, created_by, company_code)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (name, category, price, currency, user_id, company_code))
        conn.commit()
        return cursor.lastrowid


def update_custom_metal_hardware(hw_id, name, category, price, currency='RUB', company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE custom_metal_hardware SET name = ?, category = ?, price = ?, currency = ? WHERE id = ? AND company_code = ?
        ''', (name, category, price, currency, hw_id, company_code))
        conn.commit()


def delete_custom_metal_hardware(hw_id, company_code=ENTRANCE_INTERIOR_COMPANY_CODE):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE custom_metal_hardware SET is_active = 0 WHERE id = ? AND company_code = ?', (hw_id, company_code))
        conn.commit()


def get_price_history(limit=50):
    """Получить историю изменений цен"""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT ph.*, u.full_name as user_name, bp.display_name
            FROM price_history ph
            LEFT JOIN users u ON ph.changed_by = u.id
            LEFT JOIN base_prices bp ON ph.key_name = bp.key_name
            ORDER BY ph.changed_at DESC
            LIMIT ?
        ''', (limit,))
        return [dict(row) for row in cursor.fetchall()]

# ============================================================================
# КОММЕРЧЕСКИЕ ПРЕДЛОЖЕНИЯ (КП) — сохранение, статусы, история
# ============================================================================

def _to_date_str(value):
    """Приводит date/datetime к строке для хранения в DATE-колонке."""
    if value is None:
        return None
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    return str(value)


def get_next_kp_sequence(year):
    """Следующий порядковый номер КП за год — по МАКСИМУМУ уже сохранённых
    kp_number вида 'КП-{year}-NNN...' (не просто счётчик строк, чтобы не
    словить повтор, если позицию удалили или номер правили вручную)."""
    import re
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT kp_number FROM commercial_proposals WHERE kp_number LIKE ? AND company_code = ?",
                       (f"КП-{year}-%", FIRE_COMPANY_CODE))
        rows = cursor.fetchall()
    pattern = re.compile(rf"^КП-{year}-(\d+)")
    max_seq = 0
    for row in rows:
        m = pattern.match(row['kp_number'])
        if m:
            max_seq = max(max_seq, int(m.group(1)))
    return max_seq + 1


# ============================================================================
# РЕЕСТР НОМЕРОВ ШИЛЬД (ПП-двери) — см. shield_numbers в init_db()
# ============================================================================

def get_next_shield_number(cert_type):
    """Следующий свободный номер В ПРЕДЕЛАХ типа сертификата (El/ElS/... — см.
    комментарий у CREATE TABLE shield_numbers, у каждого типа своя независимая
    последовательность) — МАКСИМУМ уже выданных для этого типа +1."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT MAX(number) as m FROM shield_numbers WHERE cert_type = ? AND company_code = ?', (cert_type, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
    return (row['m'] or 0) + 1


def issue_shield_number(number, cert_type, user_id, order_id=None, invoice_number='',
                         client_name='', item_description='', source='pasport', notes=''):
    """Резервирует номер в реестре. UNIQUE(number, cert_type) — источник правды
    против гонки (два человека почти одновременно нажали «выдать номер» для одного
    и того же типа): кто первый вставил строку, тот и получил номер, второй ловит
    ValueError и должен запросить заново."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            if order_id is not None and not cursor.execute(
                'SELECT 1 FROM orders WHERE id = ? AND company_code = ?',
                (order_id, FIRE_COMPANY_CODE),
            ).fetchone():
                raise ValueError('Заказ не найден в текущей компании')
            cursor.execute('''
                INSERT INTO shield_numbers
                    (number, cert_type, assigned_by, order_id, invoice_number,
                     client_name, item_description, source, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (number, cert_type, user_id, order_id, invoice_number,
                  client_name, item_description, source, notes))
            conn.commit()
        except sqlite3.IntegrityError:
            raise ValueError(f"Номер {number} ({cert_type}) уже выдан — обновите страницу и запросите новый")


def get_shield_numbers(limit=300, cert_type=None):
    """Полный реестр для отображения — новые сверху. cert_type=None — все типы вперемешку."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        query = '''
            SELECT sn.*, u.full_name as assigned_by_name, o.title as order_title
            FROM shield_numbers sn
            LEFT JOIN users u ON sn.assigned_by = u.id
            LEFT JOIN orders o ON sn.order_id = o.id AND o.company_code = ?
        '''
        params = [FIRE_COMPANY_CODE]
        if cert_type:
            query += ' WHERE sn.company_code = ? AND sn.cert_type = ?'
            params.extend([FIRE_COMPANY_CODE, cert_type])
        else:
            query += ' WHERE sn.company_code = ?'
            params.append(FIRE_COMPANY_CODE)
        query += ' ORDER BY sn.cert_type, sn.number DESC LIMIT ?'
        params.append(limit)
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]


def get_shield_number_by_value(number, cert_type):
    """Кем/для чего выдан конкретный номер данного типа — для проверки перед
    ручной выдачей/повторной генерацией паспорта."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT sn.*, u.full_name as assigned_by_name, o.title as order_title
            FROM shield_numbers sn
            LEFT JOIN users u ON sn.assigned_by = u.id
            LEFT JOIN orders o ON sn.order_id = o.id AND o.company_code = ?
            WHERE sn.number = ? AND sn.cert_type = ? AND sn.company_code = ?
        ''', (FIRE_COMPANY_CODE, number, cert_type, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        return dict(row) if row else None


def save_kp(kp_data, items, user_id, kp_id=None):
    """
    Сохраняет КП в базу (создаёт новую запись или обновляет черновик).
    items — список словарей позиций (см. app.py: kp_items).
    Возвращает kp_id.
    """
    total_amount = sum(i.get('selling_price', 0) * i.get('quantity', 1) for i in items)
    for item in items:
        _reject_entrance_interior_payload(item)

    with get_db_connection() as conn:
        cursor = conn.cursor()

        if kp_id is None:
            if kp_data.get('client_id') is not None and not cursor.execute(
                'SELECT 1 FROM clients WHERE id = ? AND company_code = ?',
                (kp_data['client_id'], FIRE_COMPANY_CODE),
            ).fetchone():
                raise ValueError('Клиент не найден в текущей компании')
            if kp_data.get('order_id') is not None and not cursor.execute(
                'SELECT 1 FROM orders WHERE id = ? AND company_code = ?',
                (kp_data['order_id'], FIRE_COMPANY_CODE),
            ).fetchone():
                raise ValueError('Заказ не найден в текущей компании')
            try:
                cursor.execute('''
                    INSERT INTO commercial_proposals
                        (calculation_id, kp_number, customer_name, contact_person, kp_date,
                         valid_until, payment_terms, production_days, notes, status, total_amount,
                         created_by, client_id, order_id)
                    VALUES (0, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?)
                ''', (
                    kp_data.get('kp_number', ''), kp_data.get('customer_name', ''),
                    kp_data.get('contact_person', ''), _to_date_str(kp_data.get('kp_date')),
                    _to_date_str(kp_data.get('valid_until')), kp_data.get('payment_terms', ''),
                    kp_data.get('production_days', 10), kp_data.get('notes', ''),
                    total_amount, user_id, kp_data.get('client_id'), kp_data.get('order_id')
                ))
            except sqlite3.IntegrityError:
                raise ValueError(
                    f"КП с номером «{kp_data.get('kp_number', '')}» уже существует — измените номер КП"
                )
            kp_id = cursor.lastrowid
        else:
            if not cursor.execute(
                'SELECT 1 FROM commercial_proposals WHERE id = ? AND company_code = ?',
                (kp_id, FIRE_COMPANY_CODE),
            ).fetchone():
                raise ValueError('КП не найдено в текущей компании')
            if kp_data.get('client_id') is not None and not cursor.execute(
                'SELECT 1 FROM clients WHERE id = ? AND company_code = ?',
                (kp_data['client_id'], FIRE_COMPANY_CODE),
            ).fetchone():
                raise ValueError('Клиент не найден в текущей компании')
            if kp_data.get('order_id') is not None and not cursor.execute(
                'SELECT 1 FROM orders WHERE id = ? AND company_code = ?',
                (kp_data['order_id'], FIRE_COMPANY_CODE),
            ).fetchone():
                raise ValueError('Заказ не найден в текущей компании')
            cursor.execute('''
                UPDATE commercial_proposals
                SET customer_name = ?, contact_person = ?, kp_date = ?, valid_until = ?,
                    payment_terms = ?, production_days = ?, notes = ?, total_amount = ?, client_id = ?,
                    order_id = ?
                WHERE id = ? AND company_code = ?
            ''', (
                kp_data.get('customer_name', ''), kp_data.get('contact_person', ''),
                _to_date_str(kp_data.get('kp_date')), _to_date_str(kp_data.get('valid_until')),
                kp_data.get('payment_terms', ''), kp_data.get('production_days', 10),
                kp_data.get('notes', ''), total_amount, kp_data.get('client_id'),
                kp_data.get('order_id'), kp_id, FIRE_COMPANY_CODE
            ))
            cursor.execute('DELETE FROM kp_items WHERE kp_id = ? AND company_code = ?', (kp_id, FIRE_COMPANY_CODE))

        for idx, item in enumerate(items):
            cursor.execute('''
                INSERT INTO kp_items
                    (kp_id, item_number, door_description, width, height, panels, metal_thickness,
                     opening_type, opening_side, has_nizhnik, has_threshold, color_ral, glazing,
                     hardware, quantity, unit_price, total_price, production_days, notes, params_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                kp_id, idx + 1, item.get('_name', ''), item.get('width'), item.get('height'),
                item.get('panels'), item.get('metal_thickness'), item.get('opening'), item.get('opening_side'),
                bool(item.get('has_nizhnik', True)), 'auto' in item.get('threshold', ''),
                item.get('color_ral', ''), item.get('glazing_type', 'none'), item.get('_hardware', ''),
                item.get('quantity', 1), item.get('selling_price', 0),
                item.get('selling_price', 0) * item.get('quantity', 1), item.get('production_days', 10),
                item.get('notes', ''), json.dumps(item, default=str, ensure_ascii=False)
            ))

        conn.commit()
        return kp_id


def get_kp_list(user_id=None, limit=50):
    """Список КП: все (админ) или только свои (менеджер)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if user_id is None:
            cursor.execute('''
                SELECT cp.*, u.full_name as manager_name
                FROM commercial_proposals cp
                LEFT JOIN users u ON cp.created_by = u.id
                WHERE cp.company_code = ?
                ORDER BY cp.created_at DESC LIMIT ?
            ''', (FIRE_COMPANY_CODE, limit))
        else:
            cursor.execute('''
                SELECT cp.*, u.full_name as manager_name
                FROM commercial_proposals cp
                LEFT JOIN users u ON cp.created_by = u.id
                WHERE cp.created_by = ? AND cp.company_code = ?
                ORDER BY cp.created_at DESC LIMIT ?
            ''', (user_id, FIRE_COMPANY_CODE, limit))
        return [dict(row) for row in cursor.fetchall()]


def count_draft_kp(user_id=None):
    """Кол-во КП в статусе draft — для счётчика в сайдбаре (лёгкий COUNT, т.к.
    рендерится на КАЖДОЙ странице, не только на странице КП)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if user_id is None:
            cursor.execute("SELECT COUNT(*) FROM commercial_proposals WHERE status = 'draft' AND company_code = ?", (FIRE_COMPANY_CODE,))
        else:
            cursor.execute("SELECT COUNT(*) FROM commercial_proposals WHERE status = 'draft' AND created_by = ? AND company_code = ?",
                            (user_id, FIRE_COMPANY_CODE))
        return cursor.fetchone()[0]


def get_kp(kp_id):
    """Заголовок КП по id."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM commercial_proposals WHERE id = ? AND company_code = ?', (kp_id, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        return dict(row) if row else None


def get_kp_items(kp_id):
    """Позиции КП по id, в исходном порядке."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT ki.* FROM kp_items ki
            JOIN commercial_proposals cp ON cp.id = ki.kp_id
            WHERE ki.kp_id = ? AND ki.company_code = ? AND cp.company_code = ?
            ORDER BY ki.item_number
        ''', (kp_id, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def update_kp_status(kp_id, status):
    """Смена статуса КП: draft / sent / approved / rejected."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE commercial_proposals SET status = ? WHERE id = ? AND company_code = ?', (status, kp_id, FIRE_COMPANY_CODE))
        conn.commit()


# ============================================================================
# КЛИЕНТЫ И ЛОГ ДОКУМЕНТОВ
# ============================================================================

def create_client(name, contact_person='', phone='', email='', inn='', notes='', bitrix_company_id=None):
    """Создаёт клиента, возвращает id. bitrix_company_id — опциональная привязка к
    компании Bitrix24 (см. bitrix_sync.py), используется для дедупликации при опросе."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO clients (name, contact_person, phone, email, inn, notes, bitrix_company_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (name, contact_person, phone, email, inn, notes, bitrix_company_id))
        conn.commit()
        return cursor.lastrowid


def get_client_by_bitrix_id(bitrix_company_id):
    """Локальный клиент, уже привязанный к этой компании Bitrix24 — None, если ещё
    не создавался (используется, чтобы не плодить дубли при повторном опросе)."""
    if not bitrix_company_id:
        return None
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM clients WHERE bitrix_company_id = ? AND company_code = ?', (str(bitrix_company_id), FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        return dict(row) if row else None


def get_clients(search=None):
    """Список клиентов, отсортирован по имени. search — фильтр по подстроке в имени."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if search:
            cursor.execute('SELECT * FROM clients WHERE name LIKE ? AND company_code = ? ORDER BY name', (f'%{search}%', FIRE_COMPANY_CODE))
        else:
            cursor.execute('SELECT * FROM clients WHERE company_code = ? ORDER BY name', (FIRE_COMPANY_CODE,))
        return [dict(row) for row in cursor.fetchall()]


def get_client(client_id):
    """Карточка клиента по id."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM clients WHERE id = ? AND company_code = ?', (client_id, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        return dict(row) if row else None


def update_client(client_id, **fields):
    """Обновляет переданные поля клиента (name/contact_person/phone/email/inn/notes)."""
    if not fields:
        return
    allowed = {'name', 'contact_person', 'phone', 'email', 'inn', 'notes', 'bitrix_company_id'}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    with get_db_connection() as conn:
        cursor = conn.cursor()
        set_clause = ', '.join(f'{k} = ?' for k in fields)
        cursor.execute(f'UPDATE clients SET {set_clause} WHERE id = ? AND company_code = ?', (*fields.values(), client_id, FIRE_COMPANY_CODE))
        conn.commit()


def log_document(client_id, kp_id, doc_type, file_path, user_id):
    """Логирует факт генерации файла (kp_excel/naryad/pasport) — для истории клиента."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if client_id is not None and not cursor.execute(
            'SELECT 1 FROM clients WHERE id = ? AND company_code = ?',
            (client_id, FIRE_COMPANY_CODE),
        ).fetchone():
            raise ValueError('Клиент не найден в текущей компании')
        if kp_id is not None and not cursor.execute(
            'SELECT 1 FROM commercial_proposals WHERE id = ? AND company_code = ?',
            (kp_id, FIRE_COMPANY_CODE),
        ).fetchone():
            raise ValueError('КП не найдено в текущей компании')
        cursor.execute('''
            INSERT INTO documents (client_id, kp_id, doc_type, file_path, created_by)
            VALUES (?, ?, ?, ?, ?)
        ''', (client_id, kp_id, doc_type, file_path, user_id))
        conn.commit()
        return cursor.lastrowid


def get_client_kps(client_id):
    """Все КП клиента, новые сверху."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT cp.*, u.full_name as manager_name
            FROM commercial_proposals cp
            JOIN clients c ON c.id = cp.client_id AND c.company_code = ?
            LEFT JOIN users u ON cp.created_by = u.id
            WHERE cp.client_id = ? AND cp.company_code = ?
            ORDER BY cp.created_at DESC
        ''', (FIRE_COMPANY_CODE, client_id, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def get_client_documents(client_id):
    """Все сгенерированные документы клиента (kp_excel/naryad/pasport), новые сверху."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT d.*, u.full_name as created_by_name
            FROM documents d
            JOIN clients c ON c.id = d.client_id AND c.company_code = ?
            LEFT JOIN users u ON d.created_by = u.id
            WHERE d.client_id = ? AND d.company_code = ?
            ORDER BY d.created_at DESC
        ''', (FIRE_COMPANY_CODE, client_id, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def get_documents_by_type(doc_type, limit=50):
    """Все документы заданного типа (напр. steklo_report), новые сверху — для типов
    без привязки к client_id (внутренние документы, ср. get_client_documents)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT d.*, u.full_name as created_by_name
            FROM documents d
            LEFT JOIN users u ON d.created_by = u.id
            WHERE d.doc_type = ? AND d.company_code = ?
            ORDER BY d.created_at DESC
            LIMIT ?
        ''', (doc_type, FIRE_COMPANY_CODE, limit))
        return [dict(row) for row in cursor.fetchall()]


# ============================================================================
# ЗАКАЗЫ СТЕКЛОПАКЕТОВ ОТ ПРОДАЖНИКОВ (очередь на импорт в производство)
# ============================================================================
STEKLO_PROD_STATUSES = (
    'queued',     # В очереди
    'in_calc',    # В расчёте / комплектации
    'cutting',    # Нарезка / обработка
    'assembly',   # Сборка
    'ready',      # Готов к отгрузке
    'shipped',    # Отгружен
)


def create_steklo_sales_order(order_no, items, note, user_id):
    """Сохраняет заказ от продажника (items — список строк-позиций, та же структура,
    что steklo_report_rows). Возвращает id созданного заказа."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO steklo_sales_orders (order_no, items_json, note, status, prod_status, created_by)
            VALUES (?, ?, ?, 'new', 'queued', ?)
        ''', (order_no or None, json.dumps(items, ensure_ascii=False), note or None, user_id))
        conn.commit()
        return cursor.lastrowid


def get_steklo_sales_order(order_id):
    """Возвращает один заказ стеклопакетов по ID."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT o.*, u.full_name as created_by_name
            FROM steklo_sales_orders o
            LEFT JOIN users u ON o.created_by = u.id
            WHERE o.id = ? AND o.company_code = ?
        ''', (order_id, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        if not row:
            return None
        d = dict(row)
        d['items'] = json.loads(d['items_json'])
        if not d.get('prod_status'):
            d['prod_status'] = 'in_calc' if d.get('status') == 'imported' else 'queued'
        return d


def get_pending_steklo_sales_orders():
    """Заказы продажников со статусом 'new' (ещё не импортированы в производство),
    новые сверху."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT o.*, u.full_name as created_by_name
            FROM steklo_sales_orders o
            LEFT JOIN users u ON o.created_by = u.id
            WHERE o.status = 'new' AND o.company_code = ?
            ORDER BY o.created_at DESC
        ''', (FIRE_COMPANY_CODE,))
        rows = [dict(row) for row in cursor.fetchall()]
        for r in rows:
            r['items'] = json.loads(r['items_json'])
        return rows


def get_recent_steklo_sales_orders(limit=20):
    """Последние заказы продажников ЛЮБОГО статуса (new/imported), новые сверху —
    для «Дублировать под другим номером» на steklo_sales_order_page (решение
    пользователя 2026-09-15: пришёл заказ, надо сделать ещё несколько таких же
    под другими номерами — вместо набора состава заново)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT o.*, u.full_name as created_by_name
            FROM steklo_sales_orders o
            LEFT JOIN users u ON o.created_by = u.id
            WHERE o.company_code = ?
            ORDER BY o.created_at DESC
            LIMIT ?
        ''', (FIRE_COMPANY_CODE, limit))
        rows = [dict(row) for row in cursor.fetchall()]
        for r in rows:
            r['items'] = json.loads(r['items_json'])
        return rows


def search_steklo_sales_orders(query, limit=50):
    """Поиск заказов продажников по подстроке № заказа, ЛЮБОЙ статус (new/
    imported) — для «Старые заказы» на steklo_order_page (решение пользователя
    2026-09-15: «а если я хочу старые заказы?» — заказ, уже импортированный в
    производство, пропадает из «ждут импорта», но его может понадобиться
    добавить ПОВТОРНО — например, объединить со свежими для общей ведомости
    материалов). Пустой query — просто последние `limit` заказов."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if query:
            cursor.execute('''
                SELECT o.*, u.full_name as created_by_name
                FROM steklo_sales_orders o
                LEFT JOIN users u ON o.created_by = u.id
                WHERE o.order_no LIKE ? AND o.company_code = ?
                ORDER BY o.created_at DESC
                LIMIT ?
            ''', (f'%{query}%', FIRE_COMPANY_CODE, limit))
        else:
            cursor.execute('''
                SELECT o.*, u.full_name as created_by_name
                FROM steklo_sales_orders o
                LEFT JOIN users u ON o.created_by = u.id
                WHERE o.company_code = ?
                ORDER BY o.created_at DESC
                LIMIT ?
            ''', (FIRE_COMPANY_CODE, limit))
        rows = [dict(row) for row in cursor.fetchall()]
        for r in rows:
            r['items'] = json.loads(r['items_json'])
        return rows


def count_pending_steklo_sales_orders():
    """Кол-во заказов продажников, ждущих импорта — для бейджа в меню."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM steklo_sales_orders WHERE status = 'new' AND company_code = ?", (FIRE_COMPANY_CODE,))
        return cursor.fetchone()[0]


def mark_steklo_sales_order_imported(order_id, user_id):
    """Помечает заказ продажника как импортированный в производство."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE steklo_sales_orders
            SET status = 'imported',
                imported_by = ?,
                imported_at = CURRENT_TIMESTAMP,
                prod_status = CASE WHEN prod_status IS NULL OR prod_status = 'queued' THEN 'in_calc' ELSE prod_status END
            WHERE id = ? AND company_code = ?
        ''', (user_id, order_id, FIRE_COMPANY_CODE))
        conn.commit()


def update_steklo_sales_order_prod_status(order_id, prod_status, user_id):
    """Обновляет производственный статус запуска заказа стеклопакетов."""
    if prod_status not in STEKLO_PROD_STATUSES:
        raise ValueError(f"Недопустимый статус запуска: {prod_status}")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE steklo_sales_orders
            SET prod_status = ?,
                prod_status_updated_at = CURRENT_TIMESTAMP,
                prod_status_updated_by = ?
            WHERE id = ? AND company_code = ?
        ''', (prod_status, user_id, order_id, FIRE_COMPANY_CODE))
        conn.commit()
        return cursor.rowcount > 0


def set_steklo_sales_order_bitrix_id(order_id, spa_item_id):
    """Сохраняет ID элемента смарт-процесса Bitrix24 для заказа стеклопакетов."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE steklo_sales_orders
            SET bitrix_spa_item_id = ?
            WHERE id = ? AND company_code = ?
        ''', (str(spa_item_id), order_id, FIRE_COMPANY_CODE))
        conn.commit()


def get_recent_documents(limit=10):
    """Последние сгенерированные документы (kp_excel/naryad/pasport) по всем клиентам —
    для ленты активности на доске заказов."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT d.*, c.name as client_name, u.full_name as created_by_name
            FROM documents d
            LEFT JOIN clients c ON d.client_id = c.id AND c.company_code = ?
            LEFT JOIN users u ON d.created_by = u.id
            WHERE d.company_code = ?
            ORDER BY d.created_at DESC
            LIMIT ?
        ''', (FIRE_COMPANY_CODE, FIRE_COMPANY_CODE, limit))
        return [dict(row) for row in cursor.fetchall()]


# ============================================================================
# ЗАКАЗЫ (доска заказов)
# ============================================================================

ORDER_STAGE_CHAIN = ['new', 'kp_sent', 'approved', 'in_production', 'ready', 'shipped']


def create_order(client_id, title, notes='', ts_file_path=None, user_id=None, bitrix_deal_id=None):
    """Создаёт заказ, возвращает id. Стадия всегда начинается с 'new'. bitrix_deal_id —
    опциональная привязка к сделке Bitrix24 (см. bitrix_sync.py)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if not cursor.execute(
            'SELECT 1 FROM clients WHERE id = ? AND company_code = ?',
            (client_id, FIRE_COMPANY_CODE),
        ).fetchone():
            raise ValueError('Клиент не найден в текущей компании')
        cursor.execute('''
            INSERT INTO orders (client_id, title, ts_file_path, notes, stage, created_by, assigned_to, bitrix_deal_id)
            VALUES (?, ?, ?, ?, 'new', ?, ?, ?)
        ''', (client_id, title, ts_file_path, notes, user_id, user_id, bitrix_deal_id))
        order_id = cursor.lastrowid
        cursor.execute('''
            INSERT INTO order_stage_history (order_id, stage, changed_by) VALUES (?, 'new', ?)
        ''', (order_id, user_id))
        conn.commit()
        return order_id


def get_orders(stage=None, archived=False):
    """Заказы (с именем клиента, позициями и суммами), новые сверху. stage — фильтр по конкретной стадии."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        base_sql = '''
            SELECT o.*,
                   COALESCE(NULLIF(o.client_name, ''), c.name, 'Без клиента') as client_display_name,
                   COUNT(oi.id) as positions_count,
                   COALESCE(SUM(oi.quantity), 0) as total_doors_count,
                   COALESCE(SUM(oi.total_price), 0) as total_amount,
                   u.full_name as created_by_name,
                   ua.full_name as assigned_to_name,
                   uar.full_name as archived_by_name
            FROM orders o
            LEFT JOIN clients c ON o.client_id = c.id AND c.company_code = ?
            LEFT JOIN users u ON o.created_by = u.id
            LEFT JOIN users ua ON o.assigned_to = ua.id
            LEFT JOIN users uar ON o.archived_by = uar.id
            LEFT JOIN order_items oi ON o.id = oi.order_id AND oi.company_code = ?
        '''
        if stage:
            sql = base_sql + ' WHERE o.company_code = ? AND o.stage = ? AND ' + ('o.archived_at IS NOT NULL' if archived else 'o.archived_at IS NULL') + ' GROUP BY o.id ORDER BY o.created_at DESC'
            cursor.execute(sql, (FIRE_COMPANY_CODE, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE, stage))
        else:
            sql = base_sql + ' WHERE o.company_code = ? AND ' + ('o.archived_at IS NOT NULL' if archived else 'o.archived_at IS NULL') + ' GROUP BY o.id ORDER BY o.created_at DESC'
            cursor.execute(sql, (FIRE_COMPANY_CODE, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def count_active_orders():
    """Кол-во заказов не в стадии cancelled/shipped — для счётчика в сайдбаре
    (лёгкий COUNT вместо get_orders()+Python-фильтр, т.к. рендерится на КАЖДОЙ
    странице, не только на доске заказов)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM orders WHERE stage NOT IN ('cancelled', 'shipped') AND archived_at IS NULL AND company_code = ?", (FIRE_COMPANY_CODE,))
        return cursor.fetchone()[0]


def get_order(order_id):
    """Карточка заказа по id."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT o.*, COALESCE(NULLIF(o.client_name, ''), c.name, 'Без клиента') as client_display_name,
                   u.full_name as created_by_name, ua.full_name as assigned_to_name,
                   uar.full_name as archived_by_name
            FROM orders o
            LEFT JOIN clients c ON o.client_id = c.id AND c.company_code = ?
            LEFT JOIN users u ON o.created_by = u.id
            LEFT JOIN users ua ON o.assigned_to = ua.id
            LEFT JOIN users uar ON o.archived_by = uar.id
            WHERE o.id = ? AND o.company_code = ?
        ''', (FIRE_COMPANY_CODE, order_id, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        return dict(row) if row else None


def get_order_by_bitrix_deal_id(bitrix_deal_id):
    """Локальный заказ, уже привязанный к этой сделке Bitrix24 — None, если ещё не
    создавался (используется, чтобы не плодить дубли заказов при повторном опросе)."""
    if not bitrix_deal_id:
        return None
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM orders WHERE bitrix_deal_id = ? AND company_code = ?', (str(bitrix_deal_id), FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        return dict(row) if row else None


def update_order(order_id, **fields):
    """Обновляет переданные поля заказа."""
    allowed = {'title', 'notes', 'ts_file_path', 'stage', 'launch_date', 'ready_date', 'ship_date', 'invoice_num', 'starting_shield_num', 'client_name', 'contract_num', 'kp_snapshot_hash', 'kp_generated_at', 'kp_sent_hash', 'assigned_to'}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    with get_db_connection() as conn:
        cursor = conn.cursor()
        set_clause = ', '.join(f'{k} = ?' for k in fields)
        cursor.execute(f'UPDATE orders SET {set_clause} WHERE id = ? AND company_code = ?', (*fields.values(), order_id, FIRE_COMPANY_CODE))
        conn.commit()


def advance_order_stage(order_id, user_id=None):
    """Сдвигает заказ на следующую стадию по ORDER_STAGE_CHAIN. На 'shipped' и
    'cancelled' ничего не делает (нет следующей стадии / вне основной цепочки)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT stage FROM orders WHERE id = ? AND company_code = ?', (order_id, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        if not row or row['stage'] not in ORDER_STAGE_CHAIN:
            return
        idx = ORDER_STAGE_CHAIN.index(row['stage'])
        if idx + 1 >= len(ORDER_STAGE_CHAIN):
            return
        new_stage = ORDER_STAGE_CHAIN[idx + 1]
        cursor.execute('UPDATE orders SET stage = ? WHERE id = ? AND company_code = ?', (new_stage, order_id, FIRE_COMPANY_CODE))
        cursor.execute('INSERT INTO order_stage_history (order_id, stage, changed_by) VALUES (?, ?, ?)',
                       (order_id, new_stage, user_id))
        conn.commit()


def delete_order(order_id):
    """Безвозвратно удаляет заказ. Привязанные КП (commercial_proposals.order_id) не
    удаляются — только отвязываются (order_id -> NULL), сами КП и документы по ним
    остаются в истории клиента.

    История стадий заказа удаляется вместе с заказом: у order_stage_history нет
    каскадного удаления, и без этого удаление падало на внешнем ключе (запись
    'new' появляется уже при создании заказа, то есть она есть у любого заказа).
    Выданные по заказу номера шильд остаются в реестре и только отвязываются
    (order_id -> NULL), чтобы номер нельзя было выдать повторно.

    Возвращает True, если заказ удалён, и False, если его нет в текущей компании.
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if not cursor.execute(
            'SELECT 1 FROM orders WHERE id = ? AND company_code = ?',
            (order_id, FIRE_COMPANY_CODE),
        ).fetchone():
            return False
        cursor.execute('UPDATE commercial_proposals SET order_id = NULL WHERE order_id = ? AND company_code = ?', (order_id, FIRE_COMPANY_CODE))
        cursor.execute('UPDATE shield_numbers SET order_id = NULL WHERE order_id = ?', (order_id,))
        cursor.execute('DELETE FROM order_stage_history WHERE order_id = ?', (order_id,))
        cursor.execute('DELETE FROM orders WHERE id = ? AND company_code = ?', (order_id, FIRE_COMPANY_CODE))
        conn.commit()
    return True


def log_order_action(order_id, action, detail='', user_id=None):
    """Журнал ручных действий над заказом (отмена, снятие с производства,
    отвязка от Bitrix, замена) — по истории заказа видно, что с ним делали."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO order_actions (order_id, action, detail, created_by, company_code) VALUES (?, ?, ?, ?, ?)',
            (order_id, action, detail, user_id, FIRE_COMPANY_CODE))
        conn.commit()


def get_order_actions(order_id, limit=100):
    """Ручные действия по заказу, новые сверху."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT oa.*, u.full_name as created_by_name
            FROM order_actions oa
            LEFT JOIN users u ON oa.created_by = u.id
            WHERE oa.order_id = ? AND oa.company_code = ?
            ORDER BY oa.id DESC LIMIT ?
        """, (order_id, FIRE_COMPANY_CODE, limit))
        return [dict(row) for row in cursor.fetchall()]


def remove_order_from_production(order_id, user_id=None):
    """Снимает заказ с производства: удаляет его строки из производственного
    плана и возвращает стадию в «согласован» (в производстве/готовности она
    больше не нужна). Номера шильд, уже выданные по заказу, остаются в реестре —
    их нельзя выдать повторно."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        row = cursor.execute('SELECT stage FROM orders WHERE id = ? AND company_code = ?',
                             (order_id, FIRE_COMPANY_CODE)).fetchone()
        if not row:
            return False
        cursor.execute('DELETE FROM production_schedule WHERE order_id = ? AND company_code = ?',
                       (order_id, FIRE_COMPANY_CODE))
        removed = cursor.rowcount
        if row['stage'] in ('in_production', 'ready'):
            cursor.execute('UPDATE orders SET stage = ? WHERE id = ? AND company_code = ?',
                           ('approved', order_id, FIRE_COMPANY_CODE))
            cursor.execute('INSERT INTO order_stage_history (order_id, stage, changed_by) VALUES (?, ?, ?)',
                           (order_id, 'approved', user_id))
        conn.commit()
    log_order_action(order_id, 'removed_from_production',
                     'снят с производства (строк плана удалено: %s)' % removed, user_id)
    return True


def unlink_order_from_bitrix(order_id, user_id=None):
    """Отвязывает заказ от сделки Bitrix24 (bitrix_deal_id -> NULL). Номер сделки
    остаётся в журнале действий. После отвязки сделка снова может прийти в
    список при синхронизации — уже как новый заказ."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        row = cursor.execute('SELECT bitrix_deal_id FROM orders WHERE id = ? AND company_code = ?',
                             (order_id, FIRE_COMPANY_CODE)).fetchone()
        if not row:
            return False
        deal_id = row['bitrix_deal_id']
        cursor.execute('UPDATE orders SET bitrix_deal_id = NULL WHERE id = ? AND company_code = ?',
                       (order_id, FIRE_COMPANY_CODE))
        conn.commit()
    log_order_action(order_id, 'unlinked_from_bitrix',
                     'отвязан от сделки Bitrix #%s' % (deal_id or '—'), user_id)
    return True


def replace_order(order_id, new_invoice_num='', new_title='', user_id=None,
                  remove_from_production=True, unlink_bitrix=True):
    """Заменяет заказ копией: создаёт новый заказ с теми же позициями и связывает
    оба (replaces_order_id / replaced_by_order_id), старый — отменяет.

    Нужен, когда заказ уже ушёл в производство, а исходные данные изменились
    (например, клиент выдал другой счёт): номер наряда и шильды уже выданы и
    не переигрываются, поэтому старый заказ отменяется, а новый создаётся заново.
    Возвращает id нового заказа или None, если заказ не найден."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        old_row = cursor.execute('SELECT * FROM orders WHERE id = ? AND company_code = ?',
                                 (order_id, FIRE_COMPANY_CODE)).fetchone()
        if not old_row:
            return None
        old = dict(old_row)
        title = (new_title or '').strip() or old['title']
        cursor.execute("""
            INSERT INTO orders (client_id, title, ts_file_path, notes, stage, created_by,
                                assigned_to, invoice_num, contract_num, client_name,
                                markup_pct, markup_rub, replaces_order_id)
            VALUES (?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, ?, ?, ?)
        """, (old['client_id'], title, old['ts_file_path'], old['notes'], user_id,
              old['assigned_to'], (new_invoice_num or '').strip() or old['invoice_num'],
              old['contract_num'], old['client_name'], old['markup_pct'], old['markup_rub'],
              order_id))
        new_id = cursor.lastrowid
        # Позиции копируем как есть (размеры, цены, params_json) — новый заказ
        # должен считаться ровно так же, как старый.
        cursor.execute('SELECT * FROM order_items WHERE order_id = ? AND company_code = ? ORDER BY item_number, id',
                       (order_id, FIRE_COMPANY_CODE))
        for r in cursor.fetchall():
            item = dict(r)
            item.pop('id', None)
            item['order_id'] = new_id
            cols = ', '.join(item.keys())
            placeholders = ', '.join('?' for _ in item)
            cursor.execute('INSERT INTO order_items (%s) VALUES (%s)' % (cols, placeholders),
                           list(item.values()))
        cursor.execute('UPDATE orders SET stage = ?, replaced_by_order_id = ? WHERE id = ? AND company_code = ?',
                       ('cancelled', new_id, order_id, FIRE_COMPANY_CODE))
        cursor.execute('INSERT INTO order_stage_history (order_id, stage, changed_by) VALUES (?, ?, ?)',
                       (order_id, 'cancelled', user_id))
        cursor.execute('INSERT INTO order_stage_history (order_id, stage, changed_by) VALUES (?, ?, ?)',
                       (new_id, 'new', user_id))
        conn.commit()
    detail = 'заменён заказом #%s' % new_id
    if (new_invoice_num or '').strip():
        detail += ' (новый счёт %s)' % new_invoice_num.strip()
    log_order_action(order_id, 'replaced', detail, user_id)
    log_order_action(new_id, 'replacement_of', 'замена заказа #%s' % order_id, user_id)
    if remove_from_production:
        remove_order_from_production(order_id, user_id)
    if unlink_bitrix:
        unlink_order_from_bitrix(order_id, user_id)
    return new_id


def update_shield_number(shield_id, invoice_number=None, client_name=None,
                         item_description=None, notes=None, order_id=None,
                         unlink_order=False, user_id=None):
    """Правка записи реестра шильд: счёт, контрагент, описание, привязка к заказу.

    Номер шильды не перевыдаётся — он уже напечатан и стоит на изделии, поэтому
    правится только «обвязка» (счёт/контрагент/заказ). Прежние значения
    пишутся в shield_number_changes, чтобы правка оставалась в истории."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        row = cursor.execute('SELECT * FROM shield_numbers WHERE id = ? AND company_code = ?',
                             (shield_id, FIRE_COMPANY_CODE)).fetchone()
        if not row:
            return False
        row = dict(row)
        changes = []
        values = {}
        if invoice_number is not None and invoice_number != (row['invoice_number'] or ''):
            values['invoice_number'] = invoice_number
            changes.append(('invoice_number', row['invoice_number'], invoice_number))
        if client_name is not None and client_name != (row['client_name'] or ''):
            values['client_name'] = client_name
            changes.append(('client_name', row['client_name'], client_name))
        if item_description is not None and item_description != (row['item_description'] or ''):
            values['item_description'] = item_description
            changes.append(('item_description', row['item_description'], item_description))
        if notes is not None and notes != (row['notes'] or ''):
            values['notes'] = notes
            changes.append(('notes', row['notes'], notes))
        if unlink_order and row['order_id']:
            values['order_id'] = None
            changes.append(('order_id', row['order_id'], None))
        elif order_id is not None and order_id != row['order_id']:
            values['order_id'] = order_id
            changes.append(('order_id', row['order_id'], order_id))
        if not changes:
            return True
        sets = ', '.join('%s = ?' % k for k in values)
        cursor.execute('UPDATE shield_numbers SET %s WHERE id = ? AND company_code = ?' % sets,
                       list(values.values()) + [shield_id, FIRE_COMPANY_CODE])
        for field, old_value, new_value in changes:
            cursor.execute("""INSERT INTO shield_number_changes (shield_id, field, old_value, new_value, changed_by)
                              VALUES (?, ?, ?, ?, ?)""", (shield_id, field, old_value, new_value, user_id))
        conn.commit()
    return True


def get_shield_number_changes(shield_id, limit=50):
    """История правок шильды (счёт, контрагент, привязка) — новые сверху."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT c.*, u.full_name as changed_by_name
            FROM shield_number_changes c
            LEFT JOIN users u ON c.changed_by = u.id
            WHERE c.shield_id = ?
            ORDER BY c.id DESC LIMIT ?
        """, (shield_id, limit))
        return [dict(row) for row in cursor.fetchall()]


def cancel_steklo_sales_order(order_id, user_id=None):
    """Отменяет заказ стеклопакетов: ставит отметку об отмене, сам заказ остаётся
    в базе (его видно в истории)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        row = cursor.execute('SELECT id FROM steklo_sales_orders WHERE id = ? AND company_code = ?',
                             (order_id, FIRE_COMPANY_CODE)).fetchone()
        if not row:
            return False
        cursor.execute("""UPDATE steklo_sales_orders SET cancelled_at = ?, cancelled_by = ?
                          WHERE id = ? AND company_code = ?""",
                       (datetime.now().isoformat(timespec='seconds'), user_id, order_id, FIRE_COMPANY_CODE))
        conn.commit()
    return True


def reset_steklo_sales_order_production(order_id, user_id=None):
    """Возвращает заказ стеклопакетов в очередь на производство: imported -> new,
    производственный статус — в queued (заказ снова можно импортировать)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        row = cursor.execute('SELECT id FROM steklo_sales_orders WHERE id = ? AND company_code = ?',
                             (order_id, FIRE_COMPANY_CODE)).fetchone()
        if not row:
            return False
        cursor.execute("""UPDATE steklo_sales_orders
                          SET status = 'new', imported_by = NULL, imported_at = NULL,
                              prod_status = 'queued', prod_status_updated_at = ?, prod_status_updated_by = ?
                          WHERE id = ? AND company_code = ?""",
                       (datetime.now().isoformat(timespec='seconds'), user_id, order_id, FIRE_COMPANY_CODE))
        conn.commit()
    return True


def clear_steklo_sales_order_bitrix(order_id):
    """Убирает привязку заказа стеклопакетов к элементу смарт-процесса Bitrix24.
    Сам элемент в Bitrix удаляется отдельно (bitrix_sync.delete_spa_item)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE steklo_sales_orders SET bitrix_spa_item_id = NULL WHERE id = ? AND company_code = ?',
                       (order_id, FIRE_COMPANY_CODE))
        conn.commit()
        return cursor.rowcount > 0


def replace_steklo_sales_order(order_id, new_order_no, user_id=None):
    """Заменяет заказ стеклопакетов копией под новым номером: старый отменяется,
    новый создаётся с тем же составом позиций и ждёт импорта в производство."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        row = cursor.execute('SELECT * FROM steklo_sales_orders WHERE id = ? AND company_code = ?',
                             (order_id, FIRE_COMPANY_CODE)).fetchone()
        if not row:
            return None
        row = dict(row)
        cursor.execute("""INSERT INTO steklo_sales_orders (order_no, items_json, note, status, prod_status, created_by, company_code)
                          VALUES (?, ?, ?, 'new', 'queued', ?, ?)""",
                       ((new_order_no or '').strip() or row['order_no'], row['items_json'],
                        row['note'], user_id, FIRE_COMPANY_CODE))
        new_id = cursor.lastrowid
        cursor.execute("""UPDATE steklo_sales_orders
                          SET cancelled_at = ?, cancelled_by = ?, replaced_by_order_id = ?
                          WHERE id = ? AND company_code = ?""",
                       (datetime.now().isoformat(timespec='seconds'), user_id, new_id,
                        order_id, FIRE_COMPANY_CODE))
        conn.commit()
    return new_id


def set_order_archived(order_id, archived, user_id=None):
    """Архивирует заказ без удаления позиций и истории или возвращает его в работу."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'UPDATE orders SET archived_at = ?, archived_by = ? WHERE id = ? AND company_code = ?',
            (datetime.now().isoformat(timespec='seconds') if archived else None, user_id if archived else None, order_id, FIRE_COMPANY_CODE),
        )
        conn.commit()
        return cursor.rowcount > 0


def set_order_stage(order_id, stage, user_id=None):
    """Прямая установка стадии (напр. 'cancelled')."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE orders SET stage = ? WHERE id = ? AND company_code = ?', (stage, order_id, FIRE_COMPANY_CODE))
        cursor.execute('INSERT INTO order_stage_history (order_id, stage, changed_by) VALUES (?, ?, ?)',
                       (order_id, stage, user_id))
        conn.commit()


def get_order_stage_history(order_id):
    """История смены стадий заказа, старые сверху. Заказы, созданные до введения этой
    таблицы, будут иметь историю только с момента первой смены стадии после обновления."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT h.*, u.full_name as changed_by_name
            FROM order_stage_history h
            LEFT JOIN users u ON h.changed_by = u.id
            WHERE h.order_id = ? AND h.company_code = ?
              AND EXISTS (SELECT 1 FROM orders o WHERE o.id = h.order_id AND o.company_code = ?)
            ORDER BY h.changed_at ASC
        ''', (order_id, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def get_order_documents(order_id):
    """Все документы (kp_excel/naryad/pasport), сгенерированные по КП этого заказа, новые
    сверху — джойн через commercial_proposals.order_id (documents сам по себе order_id не
    хранит, только kp_id)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT d.*, u.full_name as created_by_name
            FROM documents d
            JOIN commercial_proposals cp ON d.kp_id = cp.id AND cp.company_code = ?
            LEFT JOIN users u ON d.created_by = u.id
            WHERE cp.order_id = ? AND cp.company_code = ? AND d.company_code = ?
              AND EXISTS (SELECT 1 FROM orders o WHERE o.id = cp.order_id AND o.company_code = ?)
            ORDER BY d.created_at DESC
        ''', (FIRE_COMPANY_CODE, order_id, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def get_order_kps(order_id):
    """КП, привязанные к заказу, новые сверху."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT cp.*, u.full_name as manager_name
            FROM commercial_proposals cp
            LEFT JOIN users u ON cp.created_by = u.id
            WHERE cp.order_id = ? AND cp.company_code = ?
              AND EXISTS (SELECT 1 FROM orders o WHERE o.id = cp.order_id AND o.company_code = ?)
            ORDER BY cp.created_at DESC
        ''', (order_id, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def get_order_items(order_id):
    """Список позиций (дверей) заказа."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT oi.* FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            WHERE oi.order_id = ? AND oi.company_code = ? AND o.company_code = ?
            ORDER BY oi.item_number ASC, oi.id ASC
        ''', (order_id, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def add_order_item(order_id, item_data):
    """Добавляет позицию в заказ."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if not cursor.execute('SELECT 1 FROM orders WHERE id = ? AND company_code = ?', (order_id, FIRE_COMPANY_CODE)).fetchone():
            raise ValueError('Заказ не найден в текущей компании')
        cursor.execute('SELECT COALESCE(MAX(item_number), 0) + 1 FROM order_items WHERE order_id = ? AND company_code = ?', (order_id, FIRE_COMPANY_CODE))
        next_num = cursor.fetchone()[0]

        desc = item_data.get('door_description') or item_data.get('_name') or f"Дверь {item_data.get('width', 900)}x{item_data.get('height', 2100)}"
        width = int(item_data.get('width', 900))
        height = int(item_data.get('height', 2100))
        panels = int(item_data.get('panels', 1))
        qty = int(item_data.get('quantity', 1))
        unit_cost = float(item_data.get('total_cost', 0))
        # Цена до наценок (из расчёта или вписанная вручную) и наценка/скидка позиции.
        # Итоговые unit_price/total_price считает recalc_order_prices() — с учётом
        # наценки/скидки всего заказа.
        base_unit_price = item_data.get('base_unit_price')
        if base_unit_price is None:
            base_unit_price = item_data.get('selling_price', item_data.get('unit_price', 0))
        base_unit_price = float(base_unit_price or 0)
        markup_pct = float(item_data.get('markup_pct') or 0)
        markup_rub = float(item_data.get('markup_rub') or 0)
        unit_price = base_unit_price
        total_price = unit_price * qty
        prod_days = int(item_data.get('production_days', 10))
        notes = item_data.get('notes', '')
        params_json = item_data.get('params_json')
        if not params_json:
            params_json = json.dumps(item_data.get('params', item_data), default=str, ensure_ascii=False)
        _reject_entrance_interior_payload(params_json)

        client_marking = str(item_data.get('client_marking') or '')
        cursor.execute('''
            INSERT INTO order_items
                (order_id, item_number, door_description, client_marking, width, height, panels,
                 quantity, unit_cost, base_unit_price, markup_pct, markup_rub,
                 unit_price, total_price, production_days, notes, params_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (order_id, next_num, desc, client_marking, width, height, panels, qty, unit_cost,
              base_unit_price, markup_pct, markup_rub,
              unit_price, total_price, prod_days, notes, params_json))
        conn.commit()
        item_id = cursor.lastrowid
    recalc_order_prices(order_id)
    return item_id


def delete_order_item(item_id, order_id=None):
    """Удаляет позицию и перенумеровывает оставшиеся."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT oi.order_id FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            WHERE oi.id = ? AND oi.company_code = ? AND o.company_code = ?
              AND (? IS NULL OR oi.order_id = ?)
        ''', (item_id, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE, order_id, order_id))
        row = cursor.fetchone()
        if not row:
            return False
        order_id = row['order_id']
        cursor.execute('DELETE FROM order_items WHERE id = ? AND company_code = ?', (item_id, FIRE_COMPANY_CODE))
        cursor.execute('SELECT id FROM order_items WHERE order_id = ? AND company_code = ? ORDER BY item_number ASC, id ASC', (order_id, FIRE_COMPANY_CODE))
        all_ids = [r['id'] for r in cursor.fetchall()]
        for idx, iid in enumerate(all_ids, 1):
            cursor.execute('UPDATE order_items SET item_number = ? WHERE id = ? AND company_code = ?', (idx, iid, FIRE_COMPANY_CODE))
        conn.commit()
    # Состав заказа изменился — заказная наценка/скидка перераспределяется.
    recalc_order_prices(order_id)
    return True


def update_order_item(item_id, item_data, order_id=None):
    """Обновляет параметры, количество, цены и маркировку позиции заказа."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT oi.* FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            WHERE oi.id = ? AND oi.company_code = ? AND o.company_code = ?
              AND (? IS NULL OR oi.order_id = ?)
        ''', (item_id, FIRE_COMPANY_CODE, FIRE_COMPANY_CODE, order_id, order_id))
        row = cursor.fetchone()
        if not row:
            return False
        qty = int(item_data.get('quantity', row['quantity']))
        row_keys = row.keys()
        current_base = row['unit_price']
        if 'base_unit_price' in row_keys and row['base_unit_price'] is not None:
            current_base = row['base_unit_price']
        base_unit_price = item_data.get('base_unit_price')
        if base_unit_price is None and 'unit_price' in item_data:
            # Старые вызовы передают unit_price — считаем его ценой до наценок.
            base_unit_price = item_data['unit_price']
        if base_unit_price is None:
            base_unit_price = current_base
        base_unit_price = float(base_unit_price or 0)
        markup_pct = float(item_data.get('markup_pct', row['markup_pct'] if 'markup_pct' in row_keys else 0) or 0)
        markup_rub = float(item_data.get('markup_rub', row['markup_rub'] if 'markup_rub' in row_keys else 0) or 0)
        unit_price = base_unit_price
        total_price = unit_price * qty
        notes = item_data.get('notes', row['notes'])
        desc = item_data.get('door_description', row['door_description'])
        client_marking = item_data.get('client_marking', row['client_marking'] if 'client_marking' in row.keys() else '')

        width = int(item_data.get('width', row['width']))
        height = int(item_data.get('height', row['height']))
        panels = int(item_data.get('panels', row['panels']))
        unit_cost = float(item_data.get('unit_cost', row['unit_cost']))
        if 'params' in item_data:
            _reject_entrance_interior_payload(item_data['params'])
            params_json = json.dumps(item_data['params'], ensure_ascii=False)
        else:
            params_json = item_data.get('params_json', row['params_json'])
            _reject_entrance_interior_payload(params_json)

        cursor.execute('''
            UPDATE order_items
            SET quantity = ?, base_unit_price = ?, markup_pct = ?, markup_rub = ?,
                unit_price = ?, total_price = ?, notes = ?, door_description = ?, client_marking = ?,
                width = ?, height = ?, panels = ?, unit_cost = ?, params_json = ?
            WHERE id = ? AND company_code = ?
        ''', (qty, base_unit_price, markup_pct, markup_rub,
              unit_price, total_price, notes, desc, client_marking,
              width, height, panels, unit_cost, params_json, item_id, FIRE_COMPANY_CODE))
        conn.commit()
        item_order_id = row['order_id']
    recalc_order_prices(item_order_id)
    return True


def recalc_order_prices(order_id):
    """Пересчитывает итоговые цены всех позиций заказа.

    Цена позиции = базовая цена → наценка/скидка позиции → наценка/скидка заказа
    (распределяется пропорционально сумме позиции). Вызывается после любого
    изменения состава заказа, базовых цен или наценок.
    """
    import order_pricing

    with get_db_connection() as conn:
        cursor = conn.cursor()
        order = cursor.execute(
            'SELECT markup_pct, markup_rub FROM orders WHERE id = ? AND company_code = ?',
            (order_id, FIRE_COMPANY_CODE),
        ).fetchone()
        if not order:
            return False
        rows = cursor.execute('''
            SELECT id, quantity, base_unit_price, unit_price, markup_pct, markup_rub
            FROM order_items
            WHERE order_id = ? AND company_code = ?
            ORDER BY item_number ASC, id ASC
        ''', (order_id, FIRE_COMPANY_CODE)).fetchall()
        items = []
        for row in rows:
            base = row['base_unit_price']
            if base is None:
                base = row['unit_price']
            items.append({
                'id': row['id'],
                'quantity': row['quantity'],
                'base_unit_price': base,
                'markup_pct': row['markup_pct'] or 0,
                'markup_rub': row['markup_rub'] or 0,
            })
        for row in order_pricing.recalculate_items(items, order['markup_pct'] or 0, order['markup_rub'] or 0):
            cursor.execute('''
                UPDATE order_items
                SET base_unit_price = ?, unit_price = ?, total_price = ?
                WHERE id = ? AND company_code = ?
            ''', (row['base_unit_price'], row['unit_price'], row['total_price'], row['id'], FIRE_COMPANY_CODE))
        conn.commit()
        return True


def set_order_pricing(order_id, markup_pct=0.0, markup_rub=0.0):
    """Наценка/скидка по заказу в целом: процент и рубли на весь заказ."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'UPDATE orders SET markup_pct = ?, markup_rub = ? WHERE id = ? AND company_code = ?',
            (float(markup_pct or 0), float(markup_rub or 0), order_id, FIRE_COMPANY_CODE),
        )
        conn.commit()
    return recalc_order_prices(order_id)


# ============================================================================
# ПЛАНИРОВАНИЕ И ГРАФИК ПРОИЗВОДСТВА
# ============================================================================

def get_unassigned_production_items():
    """Возвращает строчки заказов, запущенных в производство, с остатком нераспределенных дверей."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT
                oi.id AS order_item_id,
                oi.order_id,
                oi.item_number,
                oi.door_description,
                oi.width,
                oi.height,
                oi.panels,
                oi.quantity AS total_quantity,
                oi.params_json,
                o.title AS order_title,
                o.invoice_num,
                o.launch_date,
                o.ready_date,
                o.ship_date,
                c.name AS client_name,
                COALESCE((
                    SELECT SUM(ps.quantity)
                    FROM production_schedule ps
                    WHERE ps.order_item_id = oi.id
                ), 0) AS scheduled_quantity
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            JOIN clients c ON c.id = o.client_id
            WHERE o.company_code = 'fire_doors'
              AND o.stage IN ('in_production', 'approved')
              AND o.archived_at IS NULL
            ORDER BY o.id DESC, oi.item_number ASC
        ''')
        rows = cursor.fetchall()
        result = []
        for r in rows:
            d = dict(r)
            total = int(d['total_quantity'] or 0)
            sched = int(d['scheduled_quantity'] or 0)
            d['remaining_quantity'] = max(0, total - sched)
            try:
                params = json.loads(d.get('params_json') or '{}')
            except Exception:
                params = {}
            d['color_ral'] = params.get('color_ral') or ''
            d['glazing_type'] = params.get('glazing_type') or 'none'
            d['has_glazing'] = bool(params.get('has_glazing') or (params.get('glazing_type') and params.get('glazing_type') != 'none'))
            d['glass_width'] = params.get('glass_width') or 0
            d['glass_height'] = params.get('glass_height') or 0
            d['opening'] = params.get('opening') or ''
            d['opening_side'] = params.get('opening_side') or ''
            result.append(d)
        return result


def get_production_schedule_range(start_date: str, end_date: str):
    """Возвращает распределённые по дням партии дверей в диапазоне дат."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT
                ps.id AS schedule_id,
                ps.schedule_date,
                ps.quantity,
                ps.notes,
                ps.created_at,
                oi.id AS order_item_id,
                oi.item_number,
                oi.door_description,
                oi.width,
                oi.height,
                oi.panels,
                oi.quantity AS item_total_quantity,
                oi.params_json,
                o.id AS order_id,
                o.title AS order_title,
                o.invoice_num,
                c.name AS client_name
            FROM production_schedule ps
            JOIN order_items oi ON oi.id = ps.order_item_id
            JOIN orders o ON o.id = ps.order_id
            JOIN clients c ON c.id = o.client_id
            WHERE ps.schedule_date >= ? AND ps.schedule_date <= ?
              AND ps.company_code = 'fire_doors'
            ORDER BY ps.schedule_date ASC, ps.id ASC
        ''', (start_date, end_date))
        rows = cursor.fetchall()
        result = []
        for r in rows:
            d = dict(r)
            try:
                params = json.loads(d.get('params_json') or '{}')
            except Exception:
                params = {}
            d['color_ral'] = params.get('color_ral') or ''
            d['glazing_type'] = params.get('glazing_type') or 'none'
            d['has_glazing'] = bool(params.get('has_glazing') or (params.get('glazing_type') and params.get('glazing_type') != 'none'))
            result.append(d)
        return result


def get_daily_capacities(start_date: str, end_date: str):
    """Возвращает дневные лимиты производительности в диапазоне дат."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT date, capacity, notes
            FROM production_daily_capacity
            WHERE date >= ? AND date <= ? AND company_code = 'fire_doors'
        ''', (start_date, end_date))
        rows = {r['date']: {'capacity': r['capacity'], 'notes': r['notes']} for r in cursor.fetchall()}
        return rows


def set_daily_capacity(date_str: str, capacity: int, notes: str = ''):
    """Устанавливает или обновляет лимит производительности на конкретный день."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO production_daily_capacity (date, capacity, notes, company_code)
            VALUES (?, ?, ?, 'fire_doors')
            ON CONFLICT(date) DO UPDATE SET capacity = excluded.capacity, notes = excluded.notes
        ''', (date_str, capacity, notes))
        conn.commit()
        return True




def get_order_production_schedule(order_id):
    """Строки производственного плана по заказу (для показа и снятия с производства)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT ps.*, oi.door_description
            FROM production_schedule ps
            LEFT JOIN order_items oi ON oi.id = ps.order_item_id
            WHERE ps.order_id = ? AND ps.company_code = ?
            ORDER BY ps.schedule_date, ps.id
        """, (order_id, FIRE_COMPANY_CODE))
        return [dict(row) for row in cursor.fetchall()]


def add_production_schedule_batch(order_id: int, order_item_id: int, schedule_date: str, quantity: int, notes: str = '', user_id: int = None):
    """Добавляет партию дверей в график на указанную дату."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO production_schedule (order_id, order_item_id, schedule_date, quantity, notes, created_by, company_code)
            VALUES (?, ?, ?, ?, ?, ?, 'fire_doors')
        ''', (order_id, order_item_id, schedule_date, quantity, notes, user_id))
        new_id = cursor.lastrowid
        conn.commit()
        return new_id


def update_production_schedule_batch(schedule_id: int, quantity: int, notes: str = None):
    """Обновляет количество или комментарий в запланированной строчке."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        if notes is not None:
            cursor.execute('''
                UPDATE production_schedule
                SET quantity = ?, notes = ?
                WHERE id = ? AND company_code = 'fire_doors'
            ''', (quantity, notes, schedule_id))
        else:
            cursor.execute('''
                UPDATE production_schedule
                SET quantity = ?
                WHERE id = ? AND company_code = 'fire_doors'
            ''', (quantity, schedule_id))
        conn.commit()
        return True


def delete_production_schedule_batch(schedule_id: int):
    """Удаляет строчку из графика производства (двери возвращаются в пул)."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            DELETE FROM production_schedule
            WHERE id = ? AND company_code = 'fire_doors'
        ''', (schedule_id,))
        conn.commit()
        return True


# ============================================================================
# СБОРОЧНЫЕ ПАРТИИ ЭТИКЕТОК (ПОШТУЧНАЯ ПЕЧАТЬ И QR-ЛИСТЫ)
# ============================================================================
def _packing_order_items(conn, order_id):
    return conn.execute('''
        SELECT id, item_number, door_description, client_marking, width, height, panels, quantity, params_json
        FROM order_items WHERE order_id = ? AND company_code = ? ORDER BY item_number, id
    ''', (order_id, FIRE_COMPANY_CODE)).fetchall()


def _packing_order_signature(items):
    payload = json.dumps([dict(item) for item in items], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _create_order_from_label_specification(conn, invoice_num, user_id, specification):
    client_name = specification['client_name']
    clients = conn.execute('''
        SELECT id FROM clients WHERE company_code = ? AND LOWER(TRIM(name)) = LOWER(TRIM(?))
    ''', (FIRE_COMPANY_CODE, client_name)).fetchall()
    if len(clients) > 1:
        raise ValueError('Найдено несколько клиентов с таким названием. Уточните клиента в заказе вручную.')
    client_id = clients[0]['id'] if clients else conn.execute(
        'INSERT INTO clients (name, company_code) VALUES (?, ?)', (client_name, FIRE_COMPANY_CODE)
    ).lastrowid
    order_id = conn.execute('''
        INSERT INTO orders (client_id, title, notes, stage, created_by, assigned_to, invoice_num, company_code,
                            launch_date, ready_date, ship_date, starting_shield_num)
        VALUES (?, ?, ?, 'in_production', ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (client_id, f'Спецификация № {invoice_num}', 'Импорт производственной спецификации. Цены не рассчитаны.',
          user_id, user_id, invoice_num, FIRE_COMPANY_CODE, *specification['dates'])).lastrowid
    for number, item in enumerate(specification['items'], start=1):
        conn.execute('''
            INSERT INTO order_items (order_id, item_number, door_description, client_marking, width,
                                    height, panels, quantity, params_json, company_code)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (order_id, number, item['title'], item['marking'], item['width'], item['height'], item['panels'],
              item['quantity'], json.dumps(item['params'], ensure_ascii=False), FIRE_COMPANY_CODE))
    conn.execute('''
        INSERT INTO order_stage_history (order_id, stage, changed_by, company_code)
        VALUES (?, 'in_production', ?, ?)
    ''', (order_id, user_id, FIRE_COMPANY_CODE))
    return order_id


def create_label_batch(invoice_num: str, labels_fields: list, orientation: str = 'horizontal', source_filename: str = '', user_id: int = None, link_production_order: bool = False, validate_launch=None, verify_packing=None, create_specification_order=None, selected_order_id: int = None, resolve_packing=None):
    """Создаёт сборочную партию этикеток из распознанной спецификации.

    resolve_packing(order_items, labels_fields) -> list[int | None] — привязка каждой
    этикетки к позиции заказа; нужна для статуса печати и упаковки по строкам заказа.
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        production_order_id = None
        packing_signature = None
        packing_item_ids = None
        start_production = False
        if link_production_order:
            cursor.execute('BEGIN IMMEDIATE')
            orders = cursor.execute('''
                SELECT o.*, COALESCE(NULLIF(o.client_name, ''), c.name, 'Без клиента') AS client_display_name
                FROM orders o
                LEFT JOIN clients c ON c.id = o.client_id AND c.company_code = o.company_code
                WHERE LOWER(TRIM(o.invoice_num)) = LOWER(TRIM(?)) AND o.company_code = ? AND o.archived_at IS NULL
            ''', (invoice_num, FIRE_COMPANY_CODE)).fetchall()
            if selected_order_id is not None:
                orders = [row for row in orders if row['id'] == selected_order_id]
                if not orders:
                    raise ValueError('Выбранный заказ не найден среди действующих заказов с этим номером счёта.')
            if not orders and create_specification_order:
                if conn.execute('''
                    SELECT 1 FROM orders WHERE company_code = ? AND LOWER(TRIM(invoice_num)) = LOWER(TRIM(?))
                ''', (FIRE_COMPANY_CODE, invoice_num)).fetchone():
                    raise ValueError('Счёт уже есть у архивного заказа. Проверьте этот заказ перед повторной передачей.')
                production_order_id = _create_order_from_label_specification(
                    conn, invoice_num, user_id, create_specification_order()
                )
                orders = cursor.execute('SELECT * FROM orders WHERE id = ?', (production_order_id,)).fetchall()
                packing_signature = _packing_order_signature(_packing_order_items(conn, production_order_id))
            if not orders:
                raise ValueError(
                    f'Счёт № {invoice_num}: действующий заказ не найден. '
                    'Укажите клиента, если нужно создать новый заказ по спецификации.'
                )
            if len(orders) > 1:
                raise ValueError(
                    f'Счёт № {invoice_num}: найдено несколько действующих заказов ({len(orders)}). '
                    f'Выберите номер карточки из списка: {", ".join(str(row["id"]) for row in orders)}.'
                )
            order = orders[0]
            start_production = order['stage'] == 'approved' and validate_launch is not None
            if order['stage'] != 'in_production' and not start_production:
                raise ValueError('Передать спецификацию можно для согласованного заказа или заказа в производстве.')
            production_order_id = order['id']
            items = cursor.execute('''
                SELECT * FROM order_items WHERE order_id = ? AND company_code = ? ORDER BY item_number, id
            ''', (production_order_id, FIRE_COMPANY_CODE)).fetchall()
            qty = sum(item['quantity'] for item in items)
            if qty != len(labels_fields):
                raise ValueError(f'В заказе {qty} дверей, а в комплекте {len(labels_fields)}. Проверьте спецификацию.')
            if start_production:
                production_dates = validate_launch(dict(order), items)
            packing_items = _packing_order_items(conn, production_order_id)
            if verify_packing and verify_packing(packing_items, labels_fields):
                packing_signature = _packing_order_signature(packing_items)
            if resolve_packing is not None:
                resolved = resolve_packing(packing_items, labels_fields)
                if resolved is not None and len(resolved) == len(labels_fields):
                    packing_item_ids = resolved
        cursor.execute('''
            INSERT INTO label_batches (invoice_num, source_filename, orientation, total_doors, printed_doors, created_by, company_code, order_id, packing_order_signature)
            SELECT ?, ?, ?, ?, 0, ?, ?, ?, ?
            WHERE NOT EXISTS (
                SELECT 1 FROM label_batches
                WHERE company_code = ? AND (LOWER(TRIM(invoice_num)) = LOWER(TRIM(?)) OR order_id = ?)
            )
        ''', (invoice_num, source_filename or None, orientation or 'horizontal', len(labels_fields),
              user_id, FIRE_COMPANY_CODE, production_order_id, packing_signature, FIRE_COMPANY_CODE, invoice_num, production_order_id))
        if cursor.rowcount != 1:
            return None
        batch_id = cursor.lastrowid
        for idx, fields in enumerate(labels_fields, start=1):
            scan_code = f"LBL-{batch_id}-{idx}"
            door_num = str(fields.get('door_num') or idx)
            order_item_id = packing_item_ids[idx - 1] if packing_item_ids else None
            cursor.execute('''
                INSERT INTO label_batch_items (batch_id, seq_num, scan_code, door_num, fields_json, printed_count, order_item_id)
                VALUES (?, ?, ?, ?, ?, 0, ?)
            ''', (batch_id, idx, scan_code, door_num, json.dumps(fields, ensure_ascii=False), order_item_id))
        if start_production:
            cursor.execute("""
                UPDATE orders SET stage = 'in_production', launch_date = ?, ready_date = ?,
                                  ship_date = ?, starting_shield_num = ?
                WHERE id = ? AND company_code = ?
            """, (*production_dates, production_order_id, FIRE_COMPANY_CODE))
            cursor.execute("""
                INSERT INTO order_stage_history (order_id, stage, changed_by, company_code)
                VALUES (?, 'in_production', ?, ?)
            """, (production_order_id, user_id, FIRE_COMPANY_CODE))
        conn.commit()
        return batch_id


def get_label_batches(limit: int = 50):
    """Возвращает список сборочных партий этикеток."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT b.*, u.full_name as created_by_name
            FROM label_batches b
            LEFT JOIN users u ON b.created_by = u.id
            WHERE b.company_code = ?
            ORDER BY b.created_at DESC, b.id DESC
            LIMIT ?
        ''', (FIRE_COMPANY_CODE, limit))
        return [dict(row) for row in cursor.fetchall()]


def get_offline_label_batches():
    with get_db_connection() as conn:
        entries = conn.execute('''
            SELECT b.id, b.invoice_num, b.orientation, b.total_doors, b.printed_doors
            FROM label_batches b
            LEFT JOIN orders o ON o.id = b.order_id
            WHERE b.company_code = ?
              AND (b.order_id IS NULL OR (
                  o.stage NOT IN ('shipped', 'cancelled') AND o.archived_at IS NULL
              ))
              AND EXISTS (
                  SELECT 1 FROM label_batch_items i WHERE i.batch_id = b.id AND i.packed_at IS NULL
              )
            ORDER BY b.id DESC
        ''', (FIRE_COMPANY_CODE,)).fetchall()
        return [dict(row) for row in entries]


def get_label_batch_detail(batch_id: int):
    """Возвращает партию этикеток и все её двери."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT b.*, u.full_name as created_by_name, o.stage AS order_stage
            FROM label_batches b
            LEFT JOIN users u ON b.created_by = u.id
            LEFT JOIN orders o ON o.id = b.order_id AND o.company_code = b.company_code
            WHERE b.id = ? AND b.company_code = ?
        ''', (batch_id, FIRE_COMPANY_CODE))
        batch_row = cursor.fetchone()
        if not batch_row:
            return None
        batch = dict(batch_row)
        cursor.execute('''
            SELECT i.*, u.full_name as last_printed_by_name
            FROM label_batch_items i
            LEFT JOIN users u ON i.last_printed_by = u.id
            WHERE i.batch_id = ?
            ORDER BY i.seq_num ASC
        ''', (batch_id,))
        items = []
        for row in cursor.fetchall():
            d = dict(row)
            d['fields'] = json.loads(d['fields_json'])
            items.append(d)
        batch['items'] = items
        return batch


def get_label_batch_item_by_scan(scan_code: str):
    """Ищет позицию этикетки по QR-коду (LBL-<batch>-<seq>) или номеру."""
    code = (scan_code or '').strip().upper()
    if not code:
        return None
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT i.*, b.invoice_num, b.orientation, b.total_doors, b.printed_doors
            FROM label_batch_items i
            JOIN label_batches b ON i.batch_id = b.id
            WHERE UPPER(i.scan_code) = ? AND b.company_code = ?
        ''', (code, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        if not row:
            return None
        d = dict(row)
        d['fields'] = json.loads(d['fields_json'])
        return d


def get_label_batch_item_by_id(item_id: int):
    """Возвращает позицию этикетки по ID."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT i.*, b.invoice_num, b.orientation, b.total_doors, b.printed_doors
            FROM label_batch_items i
            JOIN label_batches b ON i.batch_id = b.id
            WHERE i.id = ? AND b.company_code = ?
        ''', (item_id, FIRE_COMPANY_CODE))
        row = cursor.fetchone()
        if not row:
            return None
        d = dict(row)
        d['fields'] = json.loads(d['fields_json'])
        return d


def assign_transom_label(batch_id: int, transom_id: int, door_id: int, is_transom) -> bool:
    with get_db_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute("""
            SELECT i.* FROM label_batch_items i
            JOIN label_batches b ON b.id = i.batch_id
            WHERE i.batch_id = ? AND b.company_code = ? AND i.id IN (?, ?)
        """, (batch_id, FIRE_COMPANY_CODE, transom_id, door_id)).fetchall()
        items = {row["id"]: row for row in rows}
        if len(items) != 2 or any(row["packed_at"] for row in rows):
            return False
        transom = json.loads(items[transom_id]["fields_json"])
        door = json.loads(items[door_id]["fields_json"])
        if not is_transom(transom) or is_transom(door):
            return False
        transom["door_num"] = items[door_id]["door_num"]
        conn.execute("UPDATE label_batch_items SET door_num = ?, fields_json = ? WHERE id = ?",
                     (transom["door_num"], json.dumps(transom, ensure_ascii=False), transom_id))
        conn.commit()
        return True


def mark_label_batch_item_printed(item_id: int, user_id: int = None, allow_duplicate: bool = True, related_ids: tuple[int, ...] = (), before_commit=None):
    """Увеличивает счётчик печати двери и обновляет printed_doors у партии."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute('SELECT batch_id, printed_count FROM label_batch_items WHERE id = ?', (item_id,))
        row = cursor.fetchone()
        if not row:
            return None
        batch_id = row['batch_id']
        ids = (item_id, *related_ids)
        if not allow_duplicate and row["printed_count"]:
            return None
        placeholders = ", ".join("?" for _ in ids)
        cursor.execute(f"""
            UPDATE label_batch_items
            SET printed_count = printed_count + 1,
                last_printed_at = CURRENT_TIMESTAMP,
                last_printed_by = ?,
                packed_by = CASE WHEN packed_at IS NULL THEN ? ELSE packed_by END,
                packed_at = COALESCE(packed_at, CURRENT_TIMESTAMP)
            WHERE batch_id = ? AND id IN ({placeholders})
        """, (user_id, user_id, batch_id, *ids))
        if cursor.rowcount != len(ids):
            conn.rollback()
            return None
        cursor.execute('''
            UPDATE label_batches
            SET printed_doors = (
                SELECT COUNT(*) FROM label_batch_items
                WHERE batch_id = ? AND printed_count > 0
            )
            WHERE id = ?
        ''', (batch_id, batch_id))
        if before_commit is not None:
            before_commit()
        _complete_verified_packing(conn, batch_id, user_id)
        conn.commit()
    return get_label_batch_item_by_id(item_id)


def get_order_packing_progress(order_id: int):
    """Сводка по всем комплектам этикеток заказа: печать, упаковка и кто делал последним.

    Возвращает None, если у заказа нет ни одного комплекта. Времена в БД — UTC.
    """
    with get_db_connection() as conn:
        batches = conn.execute('''
            SELECT COUNT(*) AS batch_count, COALESCE(SUM(total_doors), 0) AS total_doors
            FROM label_batches
            WHERE order_id = ? AND company_code = ?
        ''', (order_id, FIRE_COMPANY_CODE)).fetchone()
        if not batches or not batches['batch_count']:
            return None

        totals = conn.execute('''
            SELECT
                COUNT(i.packed_at) AS packed_doors,
                COALESCE(SUM(CASE WHEN i.printed_count > 0 THEN 1 ELSE 0 END), 0) AS printed_doors,
                MAX(i.packed_at) AS last_packed_at,
                MAX(i.last_printed_at) AS last_printed_at
            FROM label_batch_items i
            JOIN label_batches b ON b.id = i.batch_id
            WHERE b.order_id = ? AND b.company_code = ?
        ''', (order_id, FIRE_COMPANY_CODE)).fetchone()

        last_packed = conn.execute('''
            SELECT u.full_name AS name
            FROM label_batch_items i
            JOIN label_batches b ON b.id = i.batch_id
            LEFT JOIN users u ON u.id = i.packed_by
            WHERE b.order_id = ? AND b.company_code = ? AND i.packed_at IS NOT NULL
            ORDER BY i.packed_at DESC, i.id DESC
            LIMIT 1
        ''', (order_id, FIRE_COMPANY_CODE)).fetchone()

        last_printed = conn.execute('''
            SELECT u.full_name AS name
            FROM label_batch_items i
            JOIN label_batches b ON b.id = i.batch_id
            LEFT JOIN users u ON u.id = i.last_printed_by
            WHERE b.order_id = ? AND b.company_code = ? AND i.last_printed_at IS NOT NULL
            ORDER BY i.last_printed_at DESC, i.id DESC
            LIMIT 1
        ''', (order_id, FIRE_COMPANY_CODE)).fetchone()

        return {
            'total_doors': batches['total_doors'],
            'packed_doors': totals['packed_doors'] or 0,
            'printed_doors': totals['printed_doors'] or 0,
            'batch_count': batches['batch_count'],
            'last_packed_at': totals['last_packed_at'],
            'last_packed_by_name': last_packed['name'] if last_packed else None,
            'last_printed_at': totals['last_printed_at'],
            'last_printed_by_name': last_printed['name'] if last_printed else None,
        }


def get_order_items_packing_progress(order_id: int):
    """Статус печати и упаковки по каждой позиции заказа — по привязанным этикеткам."""
    with get_db_connection() as conn:
        rows = conn.execute('''
            SELECT i.order_item_id,
                   COUNT(*) AS total_doors,
                   SUM(CASE WHEN i.printed_count > 0 THEN 1 ELSE 0 END) AS printed_doors,
                   COUNT(i.packed_at) AS packed_doors,
                   MAX(i.last_printed_at) AS last_printed_at,
                   MAX(i.packed_at) AS last_packed_at,
                   (SELECT u.full_name FROM label_batch_items x
                    JOIN label_batches bx ON bx.id = x.batch_id
                    LEFT JOIN users u ON u.id = x.last_printed_by
                    WHERE bx.order_id = ? AND bx.company_code = ? AND x.order_item_id = i.order_item_id
                      AND x.last_printed_at IS NOT NULL
                    ORDER BY x.last_printed_at DESC, x.id DESC LIMIT 1) AS last_printed_by_name,
                   (SELECT u.full_name FROM label_batch_items x
                    JOIN label_batches bx ON bx.id = x.batch_id
                    LEFT JOIN users u ON u.id = x.packed_by
                    WHERE bx.order_id = ? AND bx.company_code = ? AND x.order_item_id = i.order_item_id
                      AND x.packed_at IS NOT NULL
                    ORDER BY x.packed_at DESC, x.id DESC LIMIT 1) AS last_packed_by_name
            FROM label_batch_items i
            JOIN label_batches b ON b.id = i.batch_id
            WHERE b.order_id = ? AND b.company_code = ? AND i.order_item_id IS NOT NULL
            GROUP BY i.order_item_id
        ''', (order_id, FIRE_COMPANY_CODE, order_id, FIRE_COMPANY_CODE, order_id, FIRE_COMPANY_CODE)).fetchall()
        return {row['order_item_id']: dict(row) for row in rows}


def get_unlinked_label_items(order_id: int):
    """Этикетки комплектов заказа без привязки к позиции (комплекты до появления привязки)."""
    with get_db_connection() as conn:
        rows = conn.execute('''
            SELECT i.id, i.fields_json, i.printed_count, i.last_printed_at, i.last_printed_by,
                   i.packed_at, i.packed_by
            FROM label_batch_items i
            JOIN label_batches b ON b.id = i.batch_id
            WHERE b.order_id = ? AND b.company_code = ? AND i.order_item_id IS NULL
            ORDER BY b.id, i.seq_num
        ''', (order_id, FIRE_COMPANY_CODE)).fetchall()
        result = []
        for row in rows:
            entry = dict(row)
            entry['fields'] = json.loads(entry.pop('fields_json'))
            result.append(entry)
        return result


def get_user_names(user_ids):
    """Имена пользователей по id — для подписей последней печати и упаковки."""
    ids = sorted({user_id for user_id in user_ids if user_id})
    if not ids:
        return {}
    placeholders = ', '.join('?' for _ in ids)
    with get_db_connection() as conn:
        rows = conn.execute(
            f'SELECT id, full_name FROM users WHERE id IN ({placeholders})', ids
        ).fetchall()
        return {row['id']: row['full_name'] for row in rows}


def confirm_label_item_packed(item_id: int, batch_id: int, user_id: int, related_ids: tuple[int, ...] = ()):
    """Record physical packing once, independently of label printing."""
    with get_db_connection() as conn:
        ids = (item_id, *related_ids)
        placeholders = ", ".join("?" for _ in ids)
        cursor = conn.execute(f"""
            UPDATE label_batch_items
            SET packed_at = COALESCE(packed_at, CURRENT_TIMESTAMP),
                packed_by = CASE WHEN packed_at IS NULL THEN ? ELSE packed_by END
            WHERE id IN ({placeholders}) AND batch_id = ? AND printed_count > 0
              AND EXISTS (SELECT 1 FROM label_batches WHERE id = ? AND company_code = ?)
        """, (user_id, *ids, batch_id, batch_id, FIRE_COMPANY_CODE))
        if cursor.rowcount != len(ids):
            conn.rollback()
            return None
        _complete_verified_packing(conn, batch_id, user_id)
        conn.commit()
    return get_label_batch_detail(batch_id)


def _complete_verified_packing(conn, batch_id, user_id):
    batch = conn.execute('''
        SELECT b.order_id, b.packing_order_signature
        FROM label_batches b JOIN orders o ON o.id = b.order_id
        WHERE b.id = ? AND b.company_code = ? AND o.company_code = b.company_code
          AND o.stage = 'in_production' AND o.archived_at IS NULL
          AND LOWER(TRIM(o.invoice_num)) = LOWER(TRIM(b.invoice_num))
          AND b.packing_order_signature IS NOT NULL AND b.total_doors > 0
          AND b.total_doors = (SELECT COUNT(*) FROM label_batch_items
                               WHERE batch_id = b.id AND packed_at IS NOT NULL)
    ''', (batch_id, FIRE_COMPANY_CODE)).fetchone()
    if not batch:
        return
    order_id = batch['order_id']
    if _packing_order_signature(_packing_order_items(conn, order_id)) != batch['packing_order_signature']:
        return
    cursor = conn.execute("""
        UPDATE orders SET stage = 'ready' WHERE id = ? AND company_code = ? AND stage = 'in_production'
    """, (order_id, FIRE_COMPANY_CODE))
    if cursor.rowcount:
        conn.execute("""
            INSERT INTO order_stage_history (order_id, stage, changed_by, company_code)
            VALUES (?, 'ready', ?, ?)
        """, (order_id, user_id, FIRE_COMPANY_CODE))


def delete_label_batch(batch_id: int):
    """Удаляет сборочную партию этикеток."""
    with get_db_connection() as conn:
        conn.execute('BEGIN IMMEDIATE')
        cursor = conn.execute(
            'SELECT id FROM label_batches WHERE id = ? AND company_code = ?',
            (batch_id, FIRE_COMPANY_CODE),
        )
        if cursor.fetchone() is None:
            return False
        if conn.execute(
            'SELECT 1 FROM label_batch_items WHERE batch_id = ? AND packed_at IS NOT NULL LIMIT 1',
            (batch_id,),
        ).fetchone():
            raise ValueError('Комплект с подтверждённой упаковкой нельзя удалить')
        conn.execute('DELETE FROM label_batch_items WHERE batch_id = ?', (batch_id,))
        conn.execute('DELETE FROM label_batches WHERE id = ? AND company_code = ?', (batch_id, FIRE_COMPANY_CODE))
        conn.commit()
        return True


if __name__ == "__main__":
    init_db()
    print("База данных инициализирована!")
