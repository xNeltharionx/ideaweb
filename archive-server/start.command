#!/bin/bash
# Idea Web archive: sets up what's needed, starts the server and the Cloudflare tunnel.
# Double-click this file on a Mac. Close the Terminal window (or press Ctrl+C) to stop.
cd "$(dirname "$0")" || exit 1
PORT=8787

pause() { read -r -n1 -p "Press any key to close..." _; echo; }

PY=""
for p in python3 python; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then
  echo "Python 3.9 or newer is needed. Install it from https://www.python.org/downloads/ and run this again."
  pause; exit 1
fi

if [ ! -x .venv/bin/python ]; then
  echo "Creating the Python environment (first run only)..."
  "$PY" -m venv .venv || { echo "Could not create .venv."; pause; exit 1; }
fi
VPY=.venv/bin/python
if ! "$VPY" -c "import fastapi, uvicorn, yt_dlp" >/dev/null 2>&1; then
  echo "Installing Python packages (first run only)..."
  "$VPY" -m pip install -q -r requirements.txt || { echo "Package install failed."; pause; exit 1; }
fi

if [ ! -s .archive_token ]; then
  "$VPY" -c "import secrets; print(secrets.token_urlsafe(32))" > .archive_token
  chmod 600 .archive_token
  echo "Created a new token in .archive_token"
fi
export ARCHIVE_TOKEN
ARCHIVE_TOKEN="$(cat .archive_token)"

if ! command -v cloudflared >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "Installing cloudflared with Homebrew (first run only)..."
    brew install cloudflared
  fi
fi
if ! command -v cloudflared >/dev/null 2>&1; then
  echo "cloudflared is missing. Install it with: brew install cloudflared   (or see https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)"
  pause; exit 1
fi

"$VPY" -m uvicorn archive_server:app --host 127.0.0.1 --port "$PORT" > server.log 2>&1 &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null' EXIT INT TERM
sleep 2
if ! kill -0 "$SERVER_PID" 2>/dev/null; then
  echo "The server did not start. Details are in server.log. Is port $PORT already in use?"
  pause; exit 1
fi

echo ""
echo "================ Idea Web archive ================"
echo "Token (paste into Archive settings in the app):"
echo "$ARCHIVE_TOKEN"
echo "Address: the https://...trycloudflare.com line printed below."
echo "=================================================="
echo ""
if [ -s tunnel_name.txt ]; then
  cloudflared tunnel run "$(cat tunnel_name.txt)"
else
  cloudflared tunnel --url "http://127.0.0.1:$PORT"
fi
echo "Tunnel stopped. The server is stopping too."
pause
