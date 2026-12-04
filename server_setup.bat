@echo off
setlocal
echo ========================================================
echo [0/5] Stopping CalcDevServer to unlock files and backing up DB...
echo ========================================================
C:\nssm\nssm.exe stop CalcDevServer >nul 2>&1
timeout /t 2 /nobreak >nul
if not exist "C:\BDK\deployment_backups" mkdir "C:\BDK\deployment_backups"
if exist "C:\BDK\Calc_dev\ng_calc.db" (
    powershell -Command "Copy-Item 'C:\BDK\Calc_dev\ng_calc.db' -Destination ('C:\BDK\deployment_backups\ng_calc_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.db')"
)
for %%F in (door_price_overrides.json steklo_price_overrides.json role_permissions.json) do (
    if exist "C:\BDK\Calc_dev\%%F" (
        powershell -Command "Copy-Item 'C:\BDK\Calc_dev\%%F' -Destination ('C:\BDK\deployment_backups\%%~nF_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '%%~xF')"
    )
)

echo ========================================================
echo [1/5] Unpacking calc_deploy.zip into C:\BDK\Calc_dev...
echo ========================================================
powershell -Command "Expand-Archive -Path 'C:\BDK\calc_deploy.zip' -DestinationPath 'C:\BDK\Calc_dev' -Force"

cd /d "C:\BDK\Calc_dev"
if errorlevel 1 (
    echo Failed to cd into C:\BDK\Calc_dev
    exit /b 1
)

echo ========================================================
echo [2/5] Setting up Python virtual environment...
echo ========================================================
if not exist ".venv" (
    python -m venv .venv
)

echo ========================================================
echo [3/5] Installing Python dependencies...
echo ========================================================
call .venv\Scripts\python.exe -m pip install --upgrade pip
call .venv\Scripts\pip install -r backend\requirements.txt

echo ========================================================
echo [4/5] Configuring Windows Firewall for port 8010...
echo ========================================================
netsh advfirewall firewall delete rule name="Calc_dev 8010" >nul 2>&1
netsh advfirewall firewall add rule name="Calc_dev 8010" dir=in action=allow protocol=TCP localport=8010

echo ========================================================
echo [5/5] Configuring NSSM Service CalcDevServer (HTTPS)...
echo ========================================================
call .venv\Scripts\python.exe backend\ensure_ssl_cert.py
C:\nssm\nssm.exe stop CalcDevServer >nul 2>&1
C:\nssm\nssm.exe install CalcDevServer "C:\BDK\Calc_dev\.venv\Scripts\python.exe" "-m uvicorn backend.main:app --host 0.0.0.0 --port 8010 --ssl-keyfile C:\BDK\Calc_dev\certs\key.pem --ssl-certfile C:\BDK\Calc_dev\certs\cert.pem" >nul 2>&1
C:\nssm\nssm.exe set CalcDevServer Application "C:\BDK\Calc_dev\.venv\Scripts\python.exe"
C:\nssm\nssm.exe set CalcDevServer AppParameters "-m uvicorn backend.main:app --host 0.0.0.0 --port 8010 --ssl-keyfile C:\BDK\Calc_dev\certs\key.pem --ssl-certfile C:\BDK\Calc_dev\certs\cert.pem"
C:\nssm\nssm.exe set CalcDevServer AppDirectory "C:\BDK\Calc_dev"
C:\nssm\nssm.exe set CalcDevServer AppStdout "C:\BDK\Calc_dev\service_stdout.log"
C:\nssm\nssm.exe set CalcDevServer AppStderr "C:\BDK\Calc_dev\service_stderr.log"
C:\nssm\nssm.exe set CalcDevServer Start SERVICE_AUTO_START
C:\nssm\nssm.exe restart CalcDevServer

echo Waiting for service to initialize...
timeout /t 5 /nobreak >nul
C:\nssm\nssm.exe status CalcDevServer

echo Setup completed successfully!

