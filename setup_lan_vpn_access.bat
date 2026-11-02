@echo off
chcp 65001 >nul
echo =====================================================================
echo  Настройка доступа к Calc_dev через локальную сеть при включенном VPN
echo =====================================================================
echo.

:: Проверка прав администратора и автоматический запрос UAC
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo Запрашиваем права администратора для настройки сети и брандмауэра...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

echo [1/3] Открытие портов 8010 и 8502 в Брандмауэре Windows...
netsh advfirewall firewall delete rule name="Calc_dev Web Server (Port 8010)" >nul 2>&1
netsh advfirewall firewall add rule name="Calc_dev Web Server (Port 8010)" dir=in action=allow protocol=TCP localport=8010 >nul 2>&1
netsh advfirewall firewall delete rule name="Calc_dev Streamlit (Port 8502)" >nul 2>&1
netsh advfirewall firewall add rule name="Calc_dev Streamlit (Port 8502)" dir=in action=allow protocol=TCP localport=8502 >nul 2>&1
echo   -> Порты 8010 и 8502 открыты для входящих подключений!

echo.
echo [2/3] Фиксация локального маршрута (чтобы VPN не перехватывал локальный трафик)...
route -p add 192.168.1.0 mask 255.255.255.0 192.168.1.1 metric 1 >nul 2>&1
echo   -> Приоритетный локальный маршрут 192.168.1.0/24 закреплен!

echo.
echo [3/3] Сетевые адреса вашего компьютера для коллег:
echo   -> В офисной/домашней сети:     http://192.168.1.132:8010
echo   -> Через Tailscale (удаленно):   http://100.109.190.119:8010
echo.
echo =====================================================================
echo  Настройка завершена! Нажмите любую клавишу для выхода...
echo =====================================================================
pause >nul
