@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo   Calc_dev: Полный запуск (Сборка React SPA + FastAPI)
echo ========================================================

set PYTHON_BIN="C:\Users\User\AppData\Local\Python\bin\python.exe"
if not exist %PYTHON_BIN% (
    set PYTHON_BIN=python
)

echo [1/3] Сборка React фронтенда...
cd /d "%~dp0frontend"
call npm run build
if %errorlevel% neq 0 (
    echo [ОШИБКА] Не удалось собрать фронтенд.
    pause
    exit /b %errorlevel%
)
cd /d "%~dp0"

echo [2/3] Открытие браузера...
start http://localhost:8010/

echo [3/3] Запуск FastAPI сервера (порт 8010)...
echo Сервер обслуживает API и собранный интерфейс React.
echo Для остановки нажмите Ctrl+C
%PYTHON_BIN% -m uvicorn backend.main:app --host 0.0.0.0 --port 8010
pause

