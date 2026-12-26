@echo off
title FixPoint Edge Server (Wokwi WS-01 + Cloud MQTT Mode)
cd /d "%~dp0"

if not exist ".env" (
    set FIXPOINT_MQTT_HOST=broker.emqx.io
    set FIXPOINT_MQTT_PORT=1883
    set FIXPOINT_MQTT_TLS=false
    set FIXPOINT_MQTT_USER=
    set FIXPOINT_MQTT_PASS=
    set FIXPOINT_SIM_USER=
    set FIXPOINT_SIM_PASS=
)
set FIXPOINT_EXTERNAL_WS01=true

echo ============================================================
echo   Starting FixPoint in Wokwi + MQTTX Cloud Broker Mode
echo   WS-01: Wokwi ESP32  /  WS-02, WS-03, BLE: Python Sim
echo ============================================================

start "" "https://wokwi.com/projects/484094781718724609"
start "" "https://mqttx.app/web-client#/recent_connections/a8fcf124-4050-4e9c-96b8-fc6a70b90f39"

python -c "import sys" >nul 2>&1
if %errorlevel% neq 0 (
    if exist "dist\FixPoint.exe" (
        echo Python not installed on this PC - launching standalone FixPoint.exe in Wokwi Cloud Mode!
        start "" "dist\FixPoint.exe"
        exit /b 0
    )
    echo Python 3 is not installed and dist\FixPoint.exe was not found.
    pause
    exit /b 1
)

python -c "import paho" >nul 2>&1 || python -m pip install -r requirements.txt

python -u run_fixpoint.py --external-broker --wokwi-ws01 --open /3d,/simulator,/
pause
