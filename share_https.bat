@echo off
REM FixPoint Remote HTTPS Sharing Script
REM Gives teammates & usability participants a public https:// URL
REM (Required by Android/iPhone browsers for live Camera QR + Microphone dBA!)
REM Make sure "python run_fixpoint.py" is already running in another window first.

echo ================================================================
echo   FixPoint Public HTTPS Tunnel Launcher
echo   Make sure "python run_fixpoint.py" is running on port 8000!
echo ================================================================
echo.

where cloudflared >nul 2>nul
if %ERRORLEVEL%==0 (
    echo [OK] Found cloudflared. Starting free Cloudflare Quick Tunnel...
    cloudflared tunnel --url http://localhost:8000
    goto :eof
)

where ssh >nul 2>nul
if %ERRORLEVEL%==0 (
    echo [OK] Using built-in Windows OpenSSH via localhost.run (no signup needed)...
    echo      Share the https://*.lhr.life link printed below with teammates!
    echo.
    ssh -o StrictHostKeyChecking=no -R 80:localhost:8000 nokey@localhost.run
    goto :eof
)

echo [!] Neither cloudflared nor ssh was found.
echo     Install Cloudflare Tunnel: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
echo     Or connect phones directly to the same Wi-Fi/Hotspot using the LAN IP shown by run_fixpoint.py.
pause
