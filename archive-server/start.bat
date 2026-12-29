@echo off
rem Idea Web archive: sets up what's needed, starts the server and the Cloudflare tunnel.
rem Double-click this file on Windows. Close the window (or press Ctrl+C) to stop.
setlocal
cd /d "%~dp0"
set PORT=8787
set PY=

where py >nul 2>nul && set PY=py -3
if not defined PY where python >nul 2>nul && set PY=python
if not defined PY (
  echo Python 3.9 or newer is needed. Install it from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)

if not exist .venv\Scripts\python.exe (
  echo Creating the Python environment ^(first run only^)...
  %PY% -m venv .venv
  if errorlevel 1 (echo Could not create .venv. & pause & exit /b 1)
)
set VPY=.venv\Scripts\python.exe
%VPY% -c "import fastapi, uvicorn, yt_dlp" >nul 2>nul
if errorlevel 1 (
  echo Installing Python packages ^(first run only^)...
  %VPY% -m pip install -q -r requirements.txt
  if errorlevel 1 (echo Package install failed. & pause & exit /b 1)
)

if not exist .archive_token (
  %VPY% -c "import secrets; print(secrets.token_urlsafe(32))" > .archive_token
  echo Created a new token in .archive_token
)
set /p ARCHIVE_TOKEN=<.archive_token

where cloudflared >nul 2>nul
if errorlevel 1 (
  where winget >nul 2>nul && (
    echo Installing cloudflared with winget ^(first run only^)...
    winget install --id Cloudflare.cloudflared -e --silent --accept-package-agreements --accept-source-agreements
  )
  where cloudflared >nul 2>nul
  if errorlevel 1 (
    echo cloudflared was installed or is missing. If it was just installed, close this window and double-click start.bat again.
    echo Otherwise install it from https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
    pause
    exit /b 1
  )
)

start "Idea Web archive server" /min %VPY% -m uvicorn archive_server:app --host 127.0.0.1 --port %PORT% > server.log 2>&1
timeout /t 3 /nobreak >nul

echo.
echo ================ Idea Web archive ================
echo Token ^(paste into Archive settings in the app^):
echo %ARCHIVE_TOKEN%
echo Address: the https://...trycloudflare.com line printed below.
echo ==================================================
echo.
if exist tunnel_name.txt (
  set /p TUNNEL=<tunnel_name.txt
  cloudflared tunnel run %TUNNEL%
) else (
  cloudflared tunnel --url http://127.0.0.1:%PORT%
)

echo Tunnel stopped. Stopping the server.
taskkill /fi "WINDOWTITLE eq Idea Web archive server*" /f >nul 2>nul
pause
