@echo off
title FixPoint Standalone Edge Prototype (All 3 Stations Local)
cd /d "%~dp0"

set FIXPOINT_MQTT_HOST=127.0.0.1
set FIXPOINT_MQTT_PORT=1883
set FIXPOINT_MQTT_TLS=false
set FIXPOINT_EXTERNAL_WS01=false
set FIXPOINT_MQTT_USER=fixpoint_edge
set FIXPOINT_MQTT_PASS=change_me_local_dev
set FIXPOINT_SIM_USER=fixpoint_ws
set FIXPOINT_SIM_PASS=change_me_ws_dev

python -c "import sys" >nul 2>&1
if %errorlevel% neq 0 (
    if exist "dist\FixPoint.exe" (
        echo Python not installed on this PC - launching standalone FixPoint.exe!
        start "" "dist\FixPoint.exe"
        exit /b 0
    )
    echo Python 3 is not installed and dist\FixPoint.exe was not found.
    pause
    exit /b 1
)

python -c "import paho" >nul 2>&1 || python -m pip install -r requirements.txt

echo Starting FixPoint Edge Prototype (Standalone Mode - All 3 Workstations)...
python -u run_fixpoint.py --demo --open /hub
pause
