"""
Аутентификация для нового FastAPI-бэкенда (Фаза 0 миграции со Streamlit, см.
план в памяти проекта — запись после "весь Calc_dev на другой стек"). Логин/
пароль проверяются через СУЩЕСТВУЮЩУЮ database.authenticate_user (та же
таблица users, тот же bcrypt-хеш, что и в Streamlit-версии — ничего в БД не
меняется, оба приложения входят одними и теми же учётками).
"""
import os
import sys
from datetime import datetime, timedelta, timezone

from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database as db

# 2026-10-29 — секрет для dev/PoC (Фаза 0). Перед реальной многопользовательской
# эксплуатацией — вынести в переменную окружения (не хардкодить в репозитории).
SECRET_KEY = os.environ.get("CALC_DEV_JWT_SECRET", "calc-dev-phase0-dev-secret-change-me")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 12  # 12 часов — рабочая смена с запасом

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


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
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise credentials_exception
    user_id = payload.get("sub")
    if user_id is None:
        raise credentials_exception
    return {
        "id": int(user_id),
        "username": payload.get("username"),
        "full_name": payload.get("full_name"),
        "role": payload.get("role"),
    }


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Требуются права администратора")
    return user


async def get_optional_user(token: Optional[str] = Depends(oauth2_scheme_optional)) -> Optional[dict]:
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        if user_id is None:
            return None
        return {
            "id": int(user_id),
            "username": payload.get("username"),
            "full_name": payload.get("full_name"),
            "role": payload.get("role"),
        }
    except JWTError:
        return None
