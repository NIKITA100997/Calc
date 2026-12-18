"""
Аутентификация для нового FastAPI-бэкенда (Фаза 0 миграции со Streamlit, см.
план в памяти проекта — запись после "весь Calc_dev на другой стек"). Логин/
пароль проверяются через СУЩЕСТВУЮЩУЮ database.authenticate_user (та же
таблица users, тот же bcrypt-хеш, что и в Streamlit-версии — ничего в БД не
меняется, оба приложения входят одними и теми же учётками).
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_env_path = os.path.join(_base_dir, ".env")
if os.path.exists(_env_path):
    with open(_env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'").strip('"'))

import database as db

# Секрет обязателен из окружения. Подписанные известным секретом токены
# позволяли бы подделать user id/права и обходить границы компаний.
SECRET_KEY = os.environ.get("CALC_DEV_JWT_SECRET")
if not SECRET_KEY:
    raise RuntimeError("CALC_DEV_JWT_SECRET не задан; безопасный запуск API невозможен")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 30  # 30 дней для непрерывной удобной работы


def decode_token(token: str) -> Optional[dict]:
    """Проверяет подпись и срок действия JWT текущим секретом."""
    if not token:
        return None
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

PERMISSIONS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "role_permissions.json")

DEFAULT_PERMISSIONS = {
    "admin": {
        "label": "Администратор / Директор",
        "view_prod_calc": True,
        "view_cutting_layout": True,
        "view_history_archive": True,
        "edit_prices": True,
        "merge_orders": True,
        "manage_users": True,
    },
    "production": {
        "label": "Начальник производства / Цех",
        "view_prod_calc": True,
        "view_cutting_layout": True,
        "view_history_archive": True,
        "edit_prices": False,
        "merge_orders": True,
        "manage_users": False,
    },
    "director": {
        "label": "Директор / Руководство",
        "view_prod_calc": True,
        "view_cutting_layout": True,
        "view_history_archive": True,
        "edit_prices": True,
        "merge_orders": True,
        "manage_users": True,
    },
    "head_sales": {
        "label": "Начальник отдела продаж",
        "view_prod_calc": False,
        "view_cutting_layout": False,
        "view_history_archive": False,
        "edit_prices": True,
        "merge_orders": True,
        "manage_users": False,
    },
    "manager": {
        "label": "Менеджер по продажам",
        "view_prod_calc": False,
        "view_cutting_layout": False,
        "view_history_archive": False,
        "edit_prices": False,
        "merge_orders": False,
        "manage_users": False,
    },
    "assembler": {
        "label": "Сборщик (печать этикеток)",
        "view_prod_calc": False,
        "view_cutting_layout": False,
        "view_history_archive": False,
        "edit_prices": False,
        "merge_orders": False,
        "manage_users": False,
    },
}


def load_role_permissions() -> dict:
    res = {k: {**v} for k, v in DEFAULT_PERMISSIONS.items()}
    if os.path.isfile(PERMISSIONS_FILE):
        try:
            with open(PERMISSIONS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                for k, v in data.items():
                    if k in res:
                        res[k].update(v)
                    else:
                        res[k] = v
        except Exception:
            pass
    return res


def save_role_permissions(perms: dict):
    with open(PERMISSIONS_FILE, "w", encoding="utf-8") as f:
        json.dump(perms, f, ensure_ascii=False, indent=2)


def get_user_permissions(role: str) -> dict:
    all_perms = load_role_permissions()
    return all_perms.get(role, DEFAULT_PERMISSIONS.get("manager", {}))


def create_access_token(user: dict) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user["id"]),
        "username": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
        "exp": expire,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def authenticate(username: str, password: str):
    """Тонкая обёртка над database.authenticate_user — не дублирует логику
    проверки пароля, только оборачивает в формат, удобный для /api/auth/login."""
    return db.authenticate_user(username, password)


async def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Не удалось подтвердить учётные данные",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_token(token)
    if not payload:
        raise credentials_exception
    user_id = payload.get("sub")
    if user_id is None:
        raise credentials_exception

    uid = int(user_id)
    user_db = db.get_user_by_id(uid)
    if not user_db:
        raise credentials_exception
    role = user_db["role"]
    username = user_db["username"]
    full_name = user_db["full_name"]

    perms = get_user_permissions(role)

    return {
        "id": uid,
        "username": username,
        "full_name": full_name,
        "role": role,
        "permissions": perms,
        "platform_admin": bool(user_db.get("platform_admin", 0)),
        "companies": db.get_user_companies(uid),
    }


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") not in ("admin", "director"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Требуются права администратора")
    return user


def require_platform_admin(user: dict = Depends(get_current_user)) -> dict:
    """Глобальные учётные записи и доступ между компаниями — только платформенному администратору."""
    if not user.get("platform_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Требуются права системного администратора")
    return user


def require_company_permission(permission_code: str):
    """Проверяет членство и permission для компании из X-Company-Code.

    Если компания одна, её можно опустить; при нескольких членствах клиент
    обязан передать выбранную компанию. Эта зависимость применяется ко всем
    будущим company-scoped API, а не только к пунктам меню.
    """
    async def _check_company_permission(
        user: dict = Depends(get_current_user),
        company_code: Optional[str] = Header(default=None, alias="X-Company-Code"),
    ) -> dict:
        memberships = user.get("companies") or []
        if not company_code:
            if len(memberships) != 1:
                raise HTTPException(status_code=400, detail="Выберите компанию в заголовке X-Company-Code")
            company_code = memberships[0]["code"]
        access = db.get_user_company_access(user["id"], company_code)
        # Cross-company bypass belongs only to the platform administrator.
        # Company admins/directors must have active membership and permissions
        # in the selected company, just like other members.
        is_super = bool(user.get("platform_admin"))
        if not access:
            if is_super:
                access = {"code": company_code, "name": company_code, "role": "admin", "permissions": {k: True for k in db.COMPANY_PERMISSION_CODES}}
            else:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет доступа к этой компании")
        if not is_super and not access["permissions"].get(permission_code, False):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Недостаточно прав для этого действия")
        return {**user, "active_company": access, "company_permissions": access["permissions"]}

    return _check_company_permission


def require_company_membership(company_code: str):
    """Require explicit membership before entering a legacy company API surface."""
    def _check_membership(user: dict = Depends(get_current_user)) -> dict:
        access = db.get_user_company_access(user["id"], company_code)
        if not access:
            if user.get("platform_admin"):
                access = {"code": company_code, "name": company_code, "role": "admin", "permissions": {k: True for k in db.COMPANY_PERMISSION_CODES}}
            else:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет доступа к этому рабочему контуру")
        return {**user, "active_company": access, "company_role": access["role"]}
    return _check_membership


async def get_fire_company_user(user: dict = Depends(get_current_user)) -> dict:
    """Return the signed-in user with role and permissions from Fire membership."""
    access = db.get_user_company_access(user['id'], db.FIRE_COMPANY_CODE)
    if not access:
        if user.get("platform_admin"):
            access = {"code": db.FIRE_COMPANY_CODE, "name": "Противопожарные двери", "role": "admin", "permissions": {k: True for k in db.COMPANY_PERMISSION_CODES}}
        else:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет доступа к компании")
    return {
        **user,
        'company_role': access['role'],
        'company_permissions': access['permissions'],
    }


def require_fire_route_permission(request: Request, user: dict = Depends(get_current_user)) -> dict:
    """Enforce action permissions for the existing fire-door API surface.

    This route table is intentionally deny-by-default. New routes must be
    explicitly assigned an action before they can be used by company members.
    """
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    method = request.method.upper()

    rules = [
        # Calculation, price, and settings APIs
        ("/api/calc/pp/schema", {"GET"}, "calculator.pp.view"),
        ("/api/calc/pp/calculate", {"POST"}, "calculator.pp.calculate"),
        ("/api/calc/pp/export-excel", {"POST"}, "documents.export"),
        ("/api/calc/pp/save", {"POST"}, "calculator.pp.calculate"),
        # Editing the price list necessarily includes reading its current values.
        ("/api/door-prices", {"GET"}, ("prices.view", "prices.edit")),
        ("/api/door-prices", {"POST", "PUT", "DELETE"}, "prices.edit"),
        ("/api/door-prices/", {"POST", "PUT", "DELETE"}, "prices.edit"),
        ("/api/naryad/variables", {"GET"}, "settings.view"),
        ("/api/naryad/fields", {"GET"}, "settings.view"),
        ("/api/naryad/bindings", {"GET"}, "settings.view"),
        ("/api/naryad/labels", {"GET"}, "settings.view"),
        ("/api/naryad/bindings", {"PUT"}, "settings.edit"),
        ("/api/naryad/labels", {"PUT"}, "settings.edit"),
        ("/api/naryad/preview", {"POST"}, "calculator.pp.view"),
        # Карточка заказа тянет значения наряда (фурнитура, петли, заклёпки, упаковка)
        ("/api/naryad/values", {"POST"}, "orders.view"),
        ("/api/naryad/download", {"POST"}, "documents.export"),
        ("/api/kp/columns", {"GET"}, "calculator.pp.view"),
        ("/api/kp/preview", {"POST"}, "calculator.pp.view"),
        ("/api/kp/download", {"POST"}, "documents.export"),
        ("/api/pasport/preview", {"GET", "POST"}, "calculator.pp.view"),
        ("/api/pasport/dictionaries", {"GET"}, "calculator.pp.view"),
        ("/api/pasport/download", {"POST"}, "documents.export"),
        ("/api/door-scheme/layout", {"POST"}, "production.view"),
        ("/api/door-scheme/offsets", {"GET"}, "settings.view"),
        ("/api/door-scheme/offsets", {"PUT"}, "settings.edit"),
        ("/api/door-scheme/door-items", {"GET"}, "production.view"),
        # Orders and related documents
        ("/api/orders/", {"GET"}, "orders.view"),
        ("/api/orders", {"GET"}, "orders.view"),
        ("/api/orders", {"POST"}, "orders.edit"),
        ("/api/orders/materials-summary", {"POST"}, "orders.view"),
        ("/api/orders/materials-summary/export-xlsx", {"POST"}, "documents.export"),
        ("/api/orders/", {"POST"}, "orders.edit"),
        ("/api/orders/{order_id}", {"GET"}, "orders.view"),
        ("/api/orders/{order_id}", {"PUT"}, "orders.edit"),
        ("/api/orders/{order_id}/assignee", {"PUT"}, "orders.manage"),
        ("/api/orders/{order_id}", {"DELETE"}, "orders.manage"),
        ("/api/orders/{order_id}/archive", {"POST"}, "orders.manage"),
        ("/api/orders/{order_id}/restore", {"POST"}, "orders.manage"),
        ("/api/orders/{order_id}/items", {"POST"}, "orders.edit"),
        ("/api/orders/{order_id}/items/{item_id}", {"GET"}, "orders.view"),
        ("/api/orders/{order_id}/items/{item_id}", {"PUT", "DELETE"}, "orders.edit"),
        ("/api/orders/{order_id}/items-titles", {"PUT"}, "orders.edit"),
        ("/api/orders/{order_id}/pricing", {"PUT"}, "orders.edit"),
        ("/api/orders/{order_id}/approve", {"POST"}, "orders.edit"),
        ("/api/orders/{order_id}/kp-excel", {"GET"}, "documents.export"),
        ("/api/orders/{order_id}/package-zip", {"GET", "POST"}, "documents.export"),
        ("/api/orders/{order_id}/naryads-zip", {"GET", "POST"}, "documents.export"),
        ("/api/orders/{order_id}/pasports-zip", {"GET"}, "documents.export"),
        ("/api/orders/{order_id}/items/{item_id}/naryad-excel", {"GET", "POST"}, "documents.export"),
        ("/api/orders/{order_id}/items/{item_id}/pasport-word", {"GET"}, "documents.export"),
        # Labels, Bitrix, glass workflow, and analytics
        ("/api/labels/preview", {"POST"}, ("calculator.pp.view", "production.manage")),
        ("/api/labels/specification/preview", {"POST"}, ("calculator.pp.view", "production.manage")),
        ("/api/labels/specification/parse", {"POST"}, ("calculator.pp.view", "production.manage")),
        ("/api/labels/specification/pdf", {"POST"}, "documents.export"),
        ("/api/labels/download-pdf", {"POST"}, "documents.export"),
        ("/api/labels/order/", {"GET"}, "documents.export"),
        ("/api/labels/batches", {"GET"}, ("calculator.pp.view", "production.view", "production.manage", "labels.assembly")),
        ("/api/labels/batches", {"POST"}, ("calculator.pp.view", "production.manage", "documents.export")),
        ("/api/labels/batches/network-printer", {"GET"}, ("labels.assembly", "settings.edit")),
        ("/api/labels/batches/network-printer", {"PUT"}, "settings.edit"),
        ("/api/labels/batches/", {"GET"}, ("calculator.pp.view", "production.view", "production.manage", "documents.export", "labels.assembly")),
        ("/api/labels/batches/", {"POST"}, ("calculator.pp.view", "production.manage", "documents.export", "labels.assembly")),
        ("/api/labels/batches/", {"DELETE"}, ("calculator.pp.view", "production.manage", "documents.export")),
        ("/api/bitrix/settings", {"GET"}, "settings.view"),
        ("/api/bitrix/settings", {"POST"}, "settings.edit"),
        ("/api/bitrix/test-connection", {"POST"}, "settings.edit"),
        ("/api/bitrix/recent-deals", {"GET"}, "orders.view"),
        ("/api/bitrix/sync", {"POST"}, "orders.manage"),
        ("/api/bitrix/orders/", {"POST"}, "orders.edit"),
        ("/api/steklo/catalog", {"GET"}, ("glass.request", "production.view")),
        ("/api/steklo/build-filling", {"POST"}, ("glass.request", "production.view")),
        ("/api/steklo/calculate", {"POST"}, "production.view"),
        ("/api/steklo/orders/pending", {"GET"}, "production.view"),
        ("/api/steklo/orders/history", {"GET"}, "history.view"),
        ("/api/steklo/orders", {"POST"}, "glass.request"),
        ("/api/steklo/orders/", {"PATCH"}, "production.manage"),
        ("/api/steklo/orders/batch-prod-status", {"POST"}, "production.manage"),
        ("/api/steklo/orders/sync-bitrix", {"POST"}, "production.manage"),
        ("/api/steklo/orders/{order_id}/import", {"POST"}, "production.manage"),
        ("/api/steklo/orders/merge-batch", {"POST"}, "production.manage"),
        ("/api/steklo/bitrix-status", {"GET"}, ("glass.request", "production.view")),
        ("/api/steklo/extract-from-door-order/", {"GET"}, "orders.view"),
        ("/api/steklo/settings", {"GET"}, "settings.view"),
        ("/api/steklo/settings", {"POST"}, "settings.edit"),
        ("/api/steklo/settings/custom/", {"POST", "DELETE"}, "settings.edit"),
        ("/api/steklo/export/", {"POST"}, "documents.export"),
        ("/api/steklo/reports/history", {"GET"}, "history.view"),
        ("/api/steklo/reports/", {"GET"}, "documents.export"),
        ("/api/steklo/reports/", {"POST"}, "history.view"),
        ("/api/steklo/orders/archive", {"GET"}, "history.view"),
        ("/api/analytics/", {"GET"}, "analytics.view"),
        # Planning / Production calendar
        ("/api/planning/shop-monitor", {"GET"}, "orders.view"),
        ("/api/planning/unassigned", {"GET"}, "orders.view"),
        ("/api/planning/schedule", {"GET"}, "orders.view"),
        ("/api/planning/schedule", {"POST"}, "orders.edit"),
        ("/api/planning/schedule/{schedule_id}", {"PUT", "DELETE"}, "orders.edit"),
        ("/api/planning/capacity", {"POST"}, "production.manage"),
        ("/api/planning/export-excel", {"GET"}, "documents.export"),
    ]
    matching = [rule for rule in rules if method in rule[1] and (
        path == rule[0] or (rule[0].endswith("/") and path.startswith(rule[0]))
    )]
    if not matching:
        raise HTTPException(status_code=403, detail="Для этого API-маршрута права ещё не настроены")
    permission = max(matching, key=lambda rule: len(rule[0]))[2]
    access = db.get_user_company_access(user["id"], "fire_doors")
    is_super = bool(user.get("platform_admin"))
    if not access:
        if is_super:
            access = {"code": "fire_doors", "name": "Противопожарные двери", "role": "admin", "permissions": {k: True for k in db.COMPANY_PERMISSION_CODES}}
        else:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет доступа к компании")
    if is_super:
        allowed = True
    else:
        allowed = (
            any(access["permissions"].get(code, False) for code in permission)
            if isinstance(permission, (list, tuple))
            else access["permissions"].get(permission, False)
        )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Недостаточно прав для этого действия")
    return {**user, "active_company": access, "company_permissions": access["permissions"]}


def require_production_or_admin(user: dict = Depends(get_current_user)) -> dict:
    perms = user.get("permissions") or {}
    if not perms.get("view_prod_calc"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к цеховому калькулятору ограничен для вашей роли (продажи).",
        )
    return user


async def get_optional_user(token: Optional[str] = Depends(oauth2_scheme_optional)) -> Optional[dict]:
    if not token:
        return None
    payload = decode_token(token)
    if not payload:
        return None
    user_id = payload.get("sub")
    if user_id is None:
        return None
    uid = int(user_id)
    user_db = db.get_user_by_id(uid)
    if not user_db:
        return None
    role = user_db["role"]
    username = user_db["username"]
    full_name = user_db["full_name"]
    return {
        "id": uid,
        "username": username,
        "full_name": full_name,
        "role": role,
        "permissions": get_user_permissions(role),
        "platform_admin": bool(user_db.get("platform_admin", 0)),
        "companies": db.get_user_companies(uid),
    }
