"""
FastAPI-бэкенд — Фаза 0 миграции Calc_dev со Streamlit на FastAPI+React.
Запускать из папки Calc_dev: uvicorn backend.main:app --port 8010 --reload

Старое Streamlit-приложение (порт 8502) продолжает работать параллельно —
оба читают/пишут один и тот же ng_calc.db (стратегия "strangler fig").
"""
import os
import sys
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel

# Автоматическая загрузка .env при наличии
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
from backend.auth import authenticate, create_access_token, get_current_user, require_admin
from backend.routers import (
    bitrix,
    calculator_pp,
    door_prices,
    door_scheme,
    kp,
    labels,
    naryad,
    orders,
    pasport,
    steklo,
)

app = FastAPI(title="Calc_dev API", version="0.0.6")

db.init_db()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(calculator_pp.router)
app.include_router(orders.router)
app.include_router(naryad.router)
app.include_router(kp.router)
app.include_router(pasport.router)
app.include_router(door_scheme.router)
app.include_router(labels.router)
app.include_router(steklo.router)
app.include_router(door_prices.router)
app.include_router(bitrix.router)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class UpdateRoleIn(BaseModel):
    role: str


class CreateUserIn(BaseModel):
    username: str
    password: str
    full_name: str
    role: str = "manager"
    phone: Optional[str] = ""
    email: Optional[str] = ""


class ChangePasswordIn(BaseModel):
    new_password: str


class SavePermissionsIn(BaseModel):
    permissions: dict


@app.post("/api/auth/login", response_model=LoginResponse)
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate(form_data.username, form_data.password)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный логин или пароль")
    token = create_access_token(user)
    role = user.get("role", "manager")
    from backend.auth import get_user_permissions
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role": role,
            "permissions": get_user_permissions(role),
        },
    }


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)):
    return user


@app.get("/api/auth/public-users")
def get_public_users():
    """Публичный список пользователей для быстрого входа/выбора."""
    users = db.get_all_users()
    return [{"id": u["id"], "username": u["username"], "full_name": u["full_name"], "role": u["role"]} for u in users]


@app.get("/api/auth/users")
def list_users(current_user: dict = Depends(require_admin)):
    """Список пользователей системы с ролями (только для администраторов)."""
    return db.get_all_users()


@app.post("/api/auth/users")
def create_new_user(data: CreateUserIn, current_user: dict = Depends(require_admin)):
    """Создание нового пользователя системы."""
    if not data.username or not data.password or not data.full_name:
        raise HTTPException(status_code=400, detail="Заполните обязательные поля: логин, пароль, ФИО")
    if data.role not in ("admin", "manager", "production", "director"):
        raise HTTPException(status_code=400, detail="Недопустимая роль")
    ok = db.create_user(data.username.strip(), data.password, data.full_name.strip(), data.role, data.phone or "", data.email or "")
    if not ok:
        raise HTTPException(status_code=400, detail="Пользователь с таким логином уже существует")
    return {"ok": True, "username": data.username}


@app.post("/api/auth/users/{user_id}/role")
def change_user_role(user_id: int, data: UpdateRoleIn, current_user: dict = Depends(require_admin)):
    """Изменение роли пользователя (admin, manager, production, director)."""
    if data.role not in ("admin", "manager", "production", "director"):
        raise HTTPException(status_code=400, detail="Недопустимая роль")
    db.update_user_role(user_id, data.role)
    return {"ok": True, "user_id": user_id, "role": data.role}


@app.post("/api/auth/users/{user_id}/password")
def change_password(user_id: int, data: ChangePasswordIn, current_user: dict = Depends(require_admin)):
    """Смена пароля пользователя администратором."""
    if not data.new_password or len(data.new_password) < 3:
        raise HTTPException(status_code=400, detail="Пароль должен содержать не менее 3 символов")
    ok = db.update_user_password(user_id, data.new_password)
    if not ok:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    return {"ok": True, "user_id": user_id}


@app.delete("/api/auth/users/{user_id}")
def remove_user(user_id: int, current_user: dict = Depends(require_admin)):
    """Удаление пользователя."""
    if user_id == 1:
        raise HTTPException(status_code=400, detail="Нельзя удалить главного администратора")
    ok = db.delete_user(user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    return {"ok": True, "user_id": user_id}


@app.post("/api/auth/impersonate/{user_id}")
def impersonate_user(user_id: int, current_user: dict = Depends(require_admin)):
    """Переключение под другого пользователя для тестирования ролевого интерфейса."""
    target_user = db.get_user_by_id(user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    token = create_access_token(target_user)
    from backend.auth import get_user_permissions
    role = target_user["role"]
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": target_user["id"],
            "username": target_user["username"],
            "full_name": target_user["full_name"],
            "role": role,
            "permissions": get_user_permissions(role),
        },
    }


@app.get("/api/auth/permissions")
def get_permissions(current_user: dict = Depends(get_current_user)):
    """Получение карты прав доступа по ролям."""
    from backend.auth import load_role_permissions
    return load_role_permissions()


@app.post("/api/auth/permissions")
def update_permissions(data: SavePermissionsIn, current_user: dict = Depends(require_admin)):
    """Сохранение прав доступа по ролям (только для администраторов)."""
    from backend.auth import save_role_permissions
    save_role_permissions(data.permissions)
    return {"ok": True}


@app.get("/api/health")
def health():
    return {"status": "ok", "version": "0.0.5"}


# Поддержка Production SPA (React Vite сборка из frontend/dist)
_frontend_dist = os.path.join(_base_dir, "frontend", "dist")
_frontend_assets = os.path.join(_frontend_dist, "assets")

if os.path.isdir(_frontend_assets):
    app.mount("/assets", StaticFiles(directory=_frontend_assets), name="static-assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/") or full_path.startswith("docs") or full_path.startswith("openapi.json"):
        raise HTTPException(status_code=404, detail="Not Found")
    
    file_path = os.path.join(_frontend_dist, full_path)
    if os.path.isfile(file_path):
        return FileResponse(file_path)
    
    index_path = os.path.join(_frontend_dist, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    
    raise HTTPException(
        status_code=404,
        detail="SPA сборка не найдена. Запустите 'npm run build' в папке frontend или используйте dev-сервер Vite."
    )

