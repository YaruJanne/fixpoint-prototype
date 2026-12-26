@echo off
title Build FixPoint Standalone Desktop App (FixPoint.exe)
cd /d "%~dp0"
echo ============================================================
echo   Building Standalone Windows App: dist\FixPoint.exe
echo ============================================================
python -m pip show pyinstaller >nul 2>&1 || python -m pip install pyinstaller
python -m PyInstaller fixpoint.spec --clean --noconfirm
if %errorlevel% neq 0 (
    echo Build failed! Check messages above.
    pause
    exit /b 1
)
echo.
echo ============================================================
echo   SUCCESS! Standalone executable created:
echo   %cd%\dist\FixPoint.exe
echo   You can copy FixPoint.exe to ANY Windows desktop!
echo ============================================================
pause
