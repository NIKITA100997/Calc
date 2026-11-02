@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ===================================================
echo 🚀 Сервисы Calc_dev (FastAPI + React)
echo ===================================================

echo [8010] Проверка бэкенда FastAPI...
powershell -NoProfile -Command "$conn = Get-NetTCPConnection -LocalPort 8010 -State Listen -ErrorAction SilentlyContinue; if (-not $conn) { Start-Process cmd.exe -ArgumentList '/k \"\"C:\Users\User\AppData\Local\Python\bin\python.exe\" -m uvicorn backend.main:app --port 8010 --host 0.0.0.0 --reload\"' -WindowStyle Minimized; Write-Host '✅ FastAPI запущен в свернутом окне' } else { Write-Host '✅ FastAPI уже работает' }"

echo [5174] Проверка фронтенда React...
powershell -NoProfile -Command "$conn = Get-NetTCPConnection -LocalPort 5174 -State Listen -ErrorAction SilentlyContinue; if (-not $conn) { Start-Process cmd.exe -ArgumentList '/k cd /d \"%~dp0frontend\" && npm run dev' -WindowStyle Minimized; Write-Host '✅ React Frontend запущен в свернутом окне' } else { Write-Host '✅ React Frontend уже работает' }"

echo.
echo ---------------------------------------------------
echo 🌐 React Frontend:  http://localhost:5174/calculator
echo ⚡ FastAPI Backend: http://127.0.0.1:8010/docs
echo 🚪 Streamlit (штатный режим): http://localhost:8502
echo ---------------------------------------------------
timeout /t 2 >nul

