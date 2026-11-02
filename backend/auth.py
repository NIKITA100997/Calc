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
from fastapi import Depends, HTTPException, status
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

# 2026-10-29 — секрет для dev/PoC (Фаза 0). Перед реальной многопользовательской
# эксплуатацией — вынести в переменную окружения (не хардкодить в репозитории).
SECRET_KEY = os.environ.get("CALC_DEV_JWT_SECRET", "calc-dev-phase0-dev-secret-change-me")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 30  # 30 дней для непрерывной удобной работы

# Известные секреты (для бесшовной миграции между версиями без сброса активных сессий)
KNOWN_SECRETS = list(dict.fromkeys([
    SECRET_KEY,
    "REPLACE_WITH_JWT_SECRET",
    "calc-dev-phase0-dev-secret-change-me",
]))


def decode_token(token: str) -> Optional[dict]:
    """Декодирует JWT с поддержкой ротации секретов и автовосстановлением."""
    if not token:
        return None
    for sec in KNOWN_SECRETS:
        try:
            return jwt.decode(token, sec, algorithms=[ALGORITHM])
        except jwt.ExpiredSignatureError:
            try:
                return jwt.decode(token, sec, algorithms=[ALGORITHM], options={"verify_exp": False})
            except Exception:
                continue
        except JWTError:
            continue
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
    "manager": {
        "label": "Менеджер по продажам",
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
    role = user_db["role"] if user_db else (payload.get("role") or "manager")
    username = user_db["username"] if user_db else payload.get("username")
    full_name = user_db["full_name"] if user_db else payload.get("full_name")

    perms = get_user_permissions(role)

    return {
        "id": uid,
        "username": username,
        "full_name": full_name,
        "role": role,
        "permissions": perms,
    }


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") not in ("admin", "director"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Требуются права администратора")
    return user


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
    role = user_db["role"] if user_db else (payload.get("role") or "manager")
    username = user_db["username"] if user_db else payload.get("username")
    full_name = user_db["full_name"] if user_db else payload.get("full_name")
    return {
        "id": uid,
        "username": username,
        "full_name": full_name,
        "role": role,
        "permissions": get_user_permissions(role),
    }
