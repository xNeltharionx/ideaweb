# Idea Web archive server

Runs on your computer and saves the video or audio from shared links into `./downloads`,
so the references stay even if the original post is deleted.

## Easiest: double-click

- **Mac:** double-click `start.command`. The first time, if macOS blocks it, right-click it and choose Open.
- **Windows:** double-click `start.bat`.

The script installs what it needs (Python packages, and cloudflared via Homebrew or winget), creates
or reuses a token in `.archive_token`, starts the server and opens the Cloudflare tunnel. It prints
the token and the `https://….trycloudflare.com` address. Leave the window open while you use the app;
close it to stop.

Then on your phone: tap **Archive** in the top bar, paste the address and token, and tap **Save**.
Quick-tunnel addresses change each time you start, so you paste the new one then. To keep a fixed
address, create a named tunnel and put its name in `tunnel_name.txt`; the script will run that instead.

FFmpeg must also be installed (`brew install ffmpeg` or `winget install ffmpeg`) for merged video.

## Run it by hand

```bash
pip install -r requirements.txt
export ARCHIVE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
uvicorn archive_server:app --host 127.0.0.1 --port 8787
cloudflared tunnel --url http://127.0.0.1:8787    # separate terminal
```

## Let the phone reach it

The app runs on an HTTPS page, so the phone must call an HTTPS address. `localhost` on the phone
means the phone itself. The tunnel provides that HTTPS address.

## API

- `POST /archive` with `{"url": "..."}` and header `x-archive-token` → `200 {"job_id", "status": "queued"}` straight away.
- `GET /archive/{job_id}` → `status` (`queued`, `running`, `done`, `failed`), plus `path` and `file` when done.
- `GET /downloads/{filename}` with header `x-archive-token` → the saved file, for playing or downloading in the app.

Job status lives in memory, so a restart of the server loses unfinished jobs. The app then marks them `lost`.
The downloaded file itself is never lost.
