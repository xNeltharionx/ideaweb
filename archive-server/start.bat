@echo off
rem Idea Web archive: sets up what's needed and starts the archive server.
rem The public address is Tailscale Funnel: https://msi.tailcb97f4.ts.net
rem Double-click this file on Windows. Close the server window to stop it.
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
%VPY% -c "import fastapi, uvicorn, yt_dlp, gallery_dl" >nul 2>nul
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

echo.
echo ================ Idea Web archive ================
echo Address: https://msi.tailcb97f4.ts.net
echo Token ^(paste into Archive settings in the app^):
echo %ARCHIVE_TOKEN%
echo ==================================================
echo.
echo Server running on port %PORT%. Close this window to stop it.
%VPY% -m uvicorn archive_server:app --host 127.0.0.1 --port %PORT%
pause
