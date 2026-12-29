# Idea Web archive server

Runs on your computer and saves the video or audio from shared links into `./downloads`,
so the references stay even if the original post is deleted.

## Run it

```bash
pip install -r requirements.txt      # ffmpeg must also be on PATH for merged video
export ARCHIVE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ARCHIVE_ORIGIN="https://xneltharionx.github.io"
uvicorn archive_server:app --host 127.0.0.1 --port 8787
```

Keep the token. You enter it once on each phone when you first share a link.

## Let the phone reach it

The app runs on an HTTPS page, so the phone can only call an HTTPS address. `localhost` on
the phone means the phone itself, so the server must be exposed at an HTTPS URL, for example:

```bash
cloudflared tunnel --url http://127.0.0.1:8787    # prints an https://….trycloudflare.com address
```

Put that address in `config.js` as `archiveEndpoint`. Quick tunnels change address on restart,
so a named tunnel or Tailscale Funnel is better for daily use.

## API

- `POST /archive` with `{"url": "..."}` and header `x-archive-token` → `200 {"job_id", "status": "queued"}` straight away.
- `GET /archive/{job_id}` → `status` (`queued`, `running`, `done`, `failed`), plus `path` and `file` when done.
- `GET /downloads/{filename}` with header `x-archive-token` → the saved file, for playing or downloading in the app.

Job status lives in memory, so a restart of the server loses unfinished jobs. The app then marks them `lost`.
The downloaded file itself is never lost.
