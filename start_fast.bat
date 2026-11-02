@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo   Calc_dev: Быстрый запуск (Без пересборки фронтенда)
echo ========================================================

set PYTHON_BIN="C:\Users\User\AppData\Local\Python\bin\python.exe"
if not exist %PYTHON_BIN% (
    set PYTHON_BIN=python
)

if not exist "%~dp0frontend\dist\index.html" (
    echo [ПРЕДУПРЕЖДЕНИЕ] Сборка frontend\dist не найдена!
    echo Выполняется первоначальная сборка...
    cd /d "%~dp0frontend"
    call npm run build
    cd /d "%~dp0"
)

echo [1/2] Открытие браузера...
start http://localhost:8010/

echo [2/2] Запуск FastAPI сервера (порт 8010)...
echo Сервер обслуживает API и интерфейс React на http://localhost:8010/
echo Для остановки нажмите Ctrl+C
%PYTHON_BIN% -m uvicorn backend.main:app --host 0.0.0.0 --port 8010
pause

