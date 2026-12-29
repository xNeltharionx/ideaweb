"""
Idea Web local archive server.

POST /archive            {"url": "https://..."}  -> 200 {"job_id": "...", "status": "queued"}
GET  /archive/{job_id}                           -> {"status": "queued|running|done|failed", "path": ..., "error": ...}

Each request is answered at once; the download runs on a background worker.
Files land in ./downloads (override with ARCHIVE_DIR). yt-dlp needs ffmpeg on
PATH to merge separate video and audio streams.

Run:
  export ARCHIVE_TOKEN="a-long-random-string"
  export ARCHIVE_ORIGIN="https://xneltharionx.github.io"
  uvicorn archive_server:app --host 127.0.0.1 --port 8787
"""

import os
import uuid
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

log = logging.getLogger("archive")

DOWNLOAD_DIR = Path(os.environ.get("ARCHIVE_DIR", "./downloads")).resolve()
TOKEN = os.environ.get("ARCHIVE_TOKEN", "")
ORIGIN = os.environ.get("ARCHIVE_ORIGIN", "https://xneltharionx.github.io")

if not TOKEN:
    raise RuntimeError("Set ARCHIVE_TOKEN before starting the archive server.")

app = FastAPI(title="Idea Web archive")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[ORIGIN],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["content-type", "x-archive-token"],
)


@app.middleware("http")
async def private_network_access(request: Request, call_next):
    # Chrome asks for this header before a public web page may call a local server.
    response = await call_next(request)
    if request.headers.get("access-control-request-private-network") == "true":
        response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


# One worker = downloads run one at a time, which keeps the queue simple and polite.
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="archive")
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def _cookie_opts() -> dict:
    """Borrow the logged-in browser session for sites like Reddit that require an account.

    Uses Firefox by default (set ARCHIVE_COOKIES_BROWSER to change it, or to "" to turn it off).
    Only enabled when a Firefox profile exists, so other sites still work without Firefox.
    """
    browser = os.environ.get("ARCHIVE_COOKIES_BROWSER", "firefox").strip()
    if not browser:
        return {}
    if browser == "firefox":
        profiles = Path(os.environ.get("APPDATA", "")) / "Mozilla" / "Firefox" / "Profiles"
        if not profiles.is_dir():
            return {}
    return {"cookiesfrombrowser": (browser,)}


def process_media(url: str) -> Path:
    """Download the video or audio at url into DOWNLOAD_DIR and return the file path."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    opts = {
        **_cookie_opts(),
        "outtmpl": str(DOWNLOAD_DIR / "%(extractor)s-%(id)s.%(ext)s"),
        "format": "bv*+ba/b",          # best video + audio, else best single file
        "merge_output_format": "mp4",
        "noplaylist": True,
        "restrictfilenames": True,
        "quiet": True,
        "no_warnings": True,
        "overwrites": False,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        requested = info.get("requested_downloads") or []
        if requested and requested[0].get("filepath"):
            return Path(requested[0]["filepath"]).resolve()
        return Path(ydl.prepare_filename(info)).resolve()


def _run(job_id: str, url: str) -> None:
    with _lock:
        _jobs[job_id]["status"] = "running"
    try:
        path = process_media(url)
        with _lock:
            _jobs[job_id].update(status="done", path=str(path), file=path.name)
        log.info("archived %s -> %s", url, path)
    except Exception as exc:  # yt-dlp raises many error types; record them all
        log.exception("archive failed for %s", url)
        with _lock:
            _jobs[job_id].update(status="failed", error=str(exc)[:500])


class ArchiveRequest(BaseModel):
    url: str


def _check_token(token: str | None) -> None:
    if token != TOKEN:
        raise HTTPException(status_code=401, detail="Bad or missing token.")


@app.post("/archive")
def archive(body: ArchiveRequest, x_archive_token: str | None = Header(default=None)):
    _check_token(x_archive_token)
    parsed = urlparse(body.url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=422, detail="Only http(s) links can be archived.")
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        _jobs[job_id] = {"status": "queued", "url": body.url.strip()}
    _pool.submit(_run, job_id, body.url.strip())
    return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=200)


@app.get("/archive/{job_id}")
def status(job_id: str, x_archive_token: str | None = Header(default=None)):
    _check_token(x_archive_token)
    with _lock:
        job = _jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Unknown job.")
        return dict(job)


@app.get("/downloads/{filename}")
def download(filename: str, x_archive_token: str | None = Header(default=None)):
    """Stream a saved file. Only plain file names inside DOWNLOAD_DIR are served."""
    _check_token(x_archive_token)
    target = (DOWNLOAD_DIR / filename).resolve()
    if target.parent != DOWNLOAD_DIR or not target.is_file():
        raise HTTPException(status_code=404, detail="No such file.")
    return FileResponse(target, filename=target.name)
