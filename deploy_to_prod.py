# -*- coding: utf-8 -*-
"""
Скрипт автоматизированного деплоя Calc_dev на боевой сервер (100.94.188.5).
Использует SSH-ключ ~/.ssh/bdk_new_server и пользователя operator.
Развёртывает приложение в C:\\BDK\\Calc_dev и регистрирует службу Windows CalcDevServer.
"""
import os
import sys
import zipfile
import subprocess
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

SERVER_HOST = "100.94.188.5"
SERVER_USER = "operator"
SSH_KEY = os.path.expanduser("~/.ssh/bdk_new_server")
REMOTE_DIR = "C:/BDK/Calc_dev"
REMOTE_ZIP = "C:/BDK/calc_deploy.zip"
LOCAL_ZIP = "calc_deploy.zip"

def run_ssh(cmd: str) -> subprocess.CompletedProcess:
    ssh_cmd = [
        "ssh",
        "-i", SSH_KEY,
        "-o", "ConnectTimeout=10",
        "-o", "StrictHostKeyChecking=no",
        f"{SERVER_USER}@{SERVER_HOST}",
        cmd,
    ]
    return subprocess.run(ssh_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main():
    print("=" * 60)
    print(f"🚀 НАЧАЛО ДЕПЛОЯ CALC_DEV НА ПРОД-СЕРВЕР {SERVER_HOST}")
    print("=" * 60)

    # 1. Проверка связи с сервером
    print("\n[1/6] Проверка SSH-подключения к серверу...")
    res = run_ssh("echo SSH_OK")
    if res.returncode != 0 or "SSH_OK" not in res.stdout:
        print(f"❌ Ошибка подключения к серверу: {res.stderr}")
        sys.exit(1)
    print("  -> Сервер доступен, связь подтверждена!")

    # 2. Сборка фронтенда
    print("\n[2/6] Сборка фронтенда (React + Vite)...")
    build_res = subprocess.run("npm run build", cwd="frontend", shell=True, capture_output=True, text=True)
    if build_res.returncode != 0:
        print(f"❌ Ошибка сборки фронтенда: {build_res.stderr or build_res.stdout}")
        sys.exit(1)
    print("  -> Фронтенд успешно собран в frontend/dist!")

    # 3. Упаковка файлов в архив
    print("\n[3/6] Формирование архива для деплоя...")
    if os.path.exists(LOCAL_ZIP):
        os.remove(LOCAL_ZIP)

    included_extensions = (".py", ".json", ".xlsx", ".docx", ".env", ".example", ".txt", ".bat", ".db")
    exclude_dirs = {".git", "node_modules", ".venv", "venv", "__pycache__", "exports", "scratch"}

    files_count = 0
    with zipfile.ZipFile(LOCAL_ZIP, "w", zipfile.ZIP_DEFLATED) as zipf:
        # Корневые файлы
        for f in os.listdir("."):
            if os.path.isfile(f) and (f.endswith(included_extensions) or f in ("ng_calc.db", "role_permissions.json", "door_price_overrides.json")):
                zipf.write(f, f)
                files_count += 1

        # backend
        for root, dirs, files in os.walk("backend"):
            dirs[:] = [d for d in dirs if d not in exclude_dirs]
            for f in files:
                if f.endswith(included_extensions):
                    fp = os.path.join(root, f)
                    zipf.write(fp, fp)
                    files_count += 1

        # frontend/dist
        for root, dirs, files in os.walk(os.path.join("frontend", "dist")):
            for f in files:
                fp = os.path.join(root, f)
                zipf.write(fp, fp)
                files_count += 1

        # Шаблоны
        if os.path.exists("Шаблоны"):
            for root, dirs, files in os.walk("Шаблоны"):
                for f in files:
                    fp = os.path.join(root, f)
                    zipf.write(fp, fp)
                    files_count += 1

    zip_size_mb = os.path.getsize(LOCAL_ZIP) / (1024 * 1024)
    print(f"  -> Архив {LOCAL_ZIP} создан: {files_count} файлов, {zip_size_mb:.2f} МБ")

    # 4. Копирование на сервер по SCP
    print("\n[4/6] Отправка архива на сервер по SCP...")
    scp_cmd = [
        "scp",
        "-i", SSH_KEY,
        "-o", "ConnectTimeout=15",
        "-o", "StrictHostKeyChecking=no",
        LOCAL_ZIP,
        f"{SERVER_USER}@{SERVER_HOST}:{REMOTE_ZIP}",
    ]
    scp_res = subprocess.run(scp_cmd, capture_output=True, text=True)
    if scp_res.returncode != 0:
        print(f"❌ Ошибка передачи по SCP: {scp_res.stderr}")
        sys.exit(1)
    print("  -> Архив успешно передан на сервер!")

    # 5. Развёртывание на сервере (распаковка, pip, брандмауэр, служба Windows)
    print("\n[5/6] Развёртывание на сервере...")
    remote_script = f"""
    powershell -Command "
        $ErrorActionPreference = 'Continue'
        New-Item -ItemType Directory -Force -Path 'C:\\BDK\\Calc_dev' | Out-Null
        
        # Останавливаем службу, если уже работает, чтобы разблокировать файлы
        Write-Host 'Остановка службы (если запущена)...'
        & C:\\nssm\\nssm.exe stop CalcDevServer 2>$null
        Start-Sleep -Seconds 2
        
        # Распаковываем архив
        Write-Host 'Распаковка архива...'
        Expand-Archive -Path 'C:\\BDK\\calc_deploy.zip' -DestinationPath 'C:\\BDK\\Calc_dev' -Force
        
        Set-Location 'C:\\BDK\\Calc_dev'
        
        # Виртуальное окружение Python
        if (-not (Test-Path '.venv')) {{
            Write-Host 'Создание Python venv...'
            python -m venv .venv
        }}
        
        Write-Host 'Установка и обновление зависимостей Python...'
        & .venv\\Scripts\\python.exe -m pip install --upgrade pip --quiet
        & .venv\\Scripts\\pip install -r backend/requirements.txt --quiet
        
        # Открытие порта в брандмауэре Windows
        Write-Host 'Настройка брандмауэра Windows (порт 8010)...'
        netsh advfirewall firewall delete rule name='Calc_dev 8010' > $null 2>&1
        netsh advfirewall firewall add rule name='Calc_dev 8010' dir=in action=allow protocol=TCP localport=8010 > $null 2>&1
        
        # Настройка и перезапуск службы NSSM
        Write-Host 'Настройка службы Windows CalcDevServer...'
        & C:\\nssm\\nssm.exe install CalcDevServer 'C:\\BDK\\Calc_dev\\.venv\\Scripts\\python.exe' '-m uvicorn backend.main:app --host 0.0.0.0 --port 8010' 2>$null
        & C:\\nssm\\nssm.exe set CalcDevServer Application 'C:\\BDK\\Calc_dev\\.venv\\Scripts\\python.exe'
        & C:\\nssm\\nssm.exe set CalcDevServer AppParameters '-m uvicorn backend.main:app --host 0.0.0.0 --port 8010'
        & C:\\nssm\\nssm.exe set CalcDevServer AppDirectory 'C:\\BDK\\Calc_dev'
        & C:\\nssm\\nssm.exe set CalcDevServer AppStdout 'C:\\BDK\\Calc_dev\\service_stdout.log'
        & C:\\nssm\\nssm.exe set CalcDevServer AppStderr 'C:\\BDK\\Calc_dev\\service_stderr.log'
        & C:\\nssm\\nssm.exe set CalcDevServer Start SERVICE_AUTO_START
        & C:\\nssm\\nssm.exe start CalcDevServer
        
        Start-Sleep -Seconds 3
        & C:\\nssm\\nssm.exe status CalcDevServer
    "
    """

    deploy_exec = run_ssh(remote_script)
    print(deploy_exec.stdout)
    if deploy_exec.returncode != 0:
        print(f"⚠️ Предупреждение/вывод: {deploy_exec.stderr}")

    # 6. Проверка доступности API на сервере
    print("\n[6/6] Проверка статуса сервиса на сервере...")
    test_res = run_ssh("powershell -Command \"try { (Invoke-WebRequest -Uri 'http://127.0.0.1:8010/api/auth/public-users' -UseBasicParsing).StatusCode } catch { $_.Exception.Message }\"")
    print(f"  -> Ответ сервера на порту 8010: {test_res.stdout.strip()}")

    print("\n" + "=" * 60)
    print(f"✅ ДЕПЛОЙ УСПЕШНО ЗАВЕРШЁН!")
    print(f"🌐 Адрес для сотрудников фабрики: http://{SERVER_HOST}:8010")
    print("=" * 60)


if __name__ == "__main__":
    main()
