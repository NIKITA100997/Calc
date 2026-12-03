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

    included_extensions = (".py", ".json", ".xlsx", ".docx", ".env", ".example", ".txt", ".bat")
    exclude_dirs = {".git", "node_modules", ".venv", "venv", "__pycache__", "exports", "scratch"}
    # Runtime-файлы, которые редактируются пользователями на проде и не должны перезаписываться при деплое
    preserve_prod_files = {
        "door_price_overrides.json",
        "steklo_price_overrides.json",
        "steklo_catalog_custom.json",
        "role_permissions.json",
    }

    files_count = 0
    with zipfile.ZipFile(LOCAL_ZIP, "w", zipfile.ZIP_DEFLATED) as zipf:
        # Корневые файлы
        for f in os.listdir("."):
            if os.path.isfile(f) and f.endswith(included_extensions):
                # Production keeps its own secrets/configuration. Never bundle
                # the developer's local .env into an archive that is unpacked
                # over the live application directory.
                if f == ".env" or f.endswith(".db") or f in preserve_prod_files:
                    continue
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
    print("\n[4/6] Отправка архива и скрипта на сервер по SCP...")
    scp_cmd = [
        "scp",
        "-O",
        "-i", SSH_KEY,
        "-o", "ConnectTimeout=30",
        "-o", "StrictHostKeyChecking=no",
        LOCAL_ZIP,
        "server_setup.bat",
        f"{SERVER_USER}@{SERVER_HOST}:C:/BDK/",
    ]
    scp_res = subprocess.run(scp_cmd, capture_output=True, text=True)
    if scp_res.returncode != 0:
        print(f"❌ Ошибка передачи по SCP: {scp_res.stderr}")
        sys.exit(1)
    print("  -> Архив и скрипт успешно переданы на сервер!")

    # 5. Развёртывание на сервере (запуск server_setup.bat)
    print("\n[5/6] Развёртывание на сервере...")
    deploy_exec = run_ssh("cmd /c C:\\BDK\\server_setup.bat")
    print(deploy_exec.stdout)
    if deploy_exec.returncode != 0:
        print(f"⚠️ Предупреждение/вывод: {deploy_exec.stderr}")

    # 6. Проверка доступности API на сервере
    print("\n[6/6] Проверка статуса сервиса на сервере...")
    health_cmd = (
        "powershell -NoProfile -Command \"$ProgressPreference='SilentlyContinue'; "
        "try { $r=Invoke-WebRequest -Uri 'http://127.0.0.1:8010/openapi.json' "
        "-UseBasicParsing -TimeoutSec 8; if ($r.StatusCode -ne 200) { exit 1 }; "
        "Write-Output ('HTTP ' + $r.StatusCode) } "
        "catch { Write-Output $_.Exception.Message; exit 1 }\""
    )
    test_res = run_ssh(health_cmd)
    print(f"  -> Ответ сервера на порту 8010: {test_res.stdout.strip() or test_res.stderr.strip()}")
    if test_res.returncode != 0 or "HTTP 200" not in test_res.stdout:
        print("❌ Healthcheck не подтвердил HTTP 200; проверьте CalcDevServer перед завершением выкладки.")
        sys.exit(1)

    print("\n" + "=" * 60)
    print(f"✅ ДЕПЛОЙ УСПЕШНО ЗАВЕРШЁН!")
    print(f"🌐 Адрес для сотрудников фабрики: http://{SERVER_HOST}:8010")
    print("=" * 60)


if __name__ == "__main__":
    main()
