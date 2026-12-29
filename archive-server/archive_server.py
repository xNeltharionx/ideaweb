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
import re
import json
import hashlib
import sys
import shutil
import uuid
import zipfile
import subprocess
import http.cookiejar
import urllib.request
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse, urlunparse, urlencode
from html import unescape

import yt_dlp
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

log = logging.getLogger("archive")

# Errors and job activity are written to archive-errors.log next to this file.
LOG_FILE = Path(__file__).resolve().parent / "archive-errors.log"
_file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
_file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
log.addHandler(_file_handler)
log.setLevel(logging.INFO)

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


_FIREFOX_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0"
_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def resolve_share_link(url: str) -> str:
    """Turn a Reddit /s/ share link into its full /comments/ address.

    Share links redirect to the real post. If the redirect can't be followed,
    the original link is returned unchanged and yt-dlp tries it as-is.
    """
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if not (host == "reddit.com" or host.endswith(".reddit.com")):
        return url
    parts = [p for p in parsed.path.split("/") if p]
    if "s" not in parts or parts.index("s") < 1:
        return url
    req = urllib.request.Request(url, headers={"User-Agent": _BROWSER_UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            final = resp.geturl()
    except Exception:
        log.warning("could not resolve Reddit share link %s", url)
        return url
    if "/comments/" not in urlparse(final).path:
        return url
    return final


_VREDD_RE = re.compile(r"https://v\.redd\.it/[A-Za-z0-9]+")


def _is_reddit(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return host == "reddit.com" or host.endswith(".reddit.com")


def reddit_video_from_html(url: str) -> str | None:
    """Load the Reddit post page with the Firefox login and return its v.redd.it video address."""
    jar = http.cookiejar.CookieJar()
    cookies = _cookie_opts()
    if cookies:
        from yt_dlp.cookies import extract_cookies_from_browser
        jar = extract_cookies_from_browser(cookies["cookiesfrombrowser"][0])
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    req = urllib.request.Request(url, headers={"User-Agent": _FIREFOX_UA})
    try:
        with opener.open(req, timeout=30) as resp:
            html = resp.read().decode("utf-8", "replace")
    except Exception:
        log.warning("could not load Reddit page %s", url)
        return None
    match = _VREDD_RE.search(html)
    return match.group(0) if match else None


def gallery_archive(url: str) -> Path:
    """Download a photo post with gallery-dl and bundle the images into one zip file."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    job_dir = DOWNLOAD_DIR / f"gallery-{uuid.uuid4().hex[:8]}"
    job_dir.mkdir(parents=True)
    try:
        cmd = [sys.executable, "-m", "gallery_dl", "-D", str(job_dir), url]
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        files = [f for f in job_dir.rglob("*") if f.is_file()]
        if not files:
            tail = (done.stderr or done.stdout or "").strip()[-300:]
            raise RuntimeError(f"gallery-dl could not download this post. {tail}")
        zip_path = DOWNLOAD_DIR / f"{job_dir.name}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(files):
                zf.write(f, arcname=f.relative_to(job_dir).as_posix())
        with zipfile.ZipFile(zip_path) as check:
            if len(check.namelist()) != len(files) or check.testzip() is not None:
                raise RuntimeError(f"zip check failed: {len(check.namelist())} of {len(files)} files saved")
        log.info("gallery %s: zipped %d files", job_dir.name, len(files))
        return zip_path.resolve()
    finally:
        # Remove the working folder only after the zip is in place; log it if Windows refuses.
        try:
            shutil.rmtree(job_dir)
        except OSError as exc:
            log.warning("could not remove temp folder %s: %s", job_dir, exc)


def _meta_content(page: str, prop: str) -> str | None:
    """Read a <meta property="..." content="..."> value from a page."""
    for tag in re.findall(r"<meta\b[^>]*>", page, flags=re.I):
        if re.search(r'(property|name)\s*=\s*["\']%s["\']' % re.escape(prop), tag, re.I):
            m = re.search(r'content\s*=\s*["\']([^"\']*)["\']', tag, re.I)
            if m:
                return unescape(m.group(1))
    return None


def _is_spotify(url: str) -> bool:
    return urlparse(url).netloc.lower() == "open.spotify.com"


def spotify_card(url: str) -> Path:
    """Save a Spotify link as a reference card: title, link and cover art. No audio.

    Spotify's track pages are empty until JavaScript runs, so the details come from
    Spotify's oEmbed endpoint instead.
    """
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    parsed = urlparse(url)
    clean = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    oembed_url = "https://open.spotify.com/oembed?" + urlencode({"url": clean})
    req = urllib.request.Request(oembed_url, headers={"User-Agent": _FIREFOX_UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        info = json.loads(resp.read().decode("utf-8", "replace"))
    title = (info.get("title") or "").strip()
    if not title:
        raise RuntimeError("Spotify did not return a title for this link.")
    cover_url = info.get("thumbnail_url")
    ident = hashlib.sha1(clean.encode()).hexdigest()[:10]
    cover_name = None
    if cover_url:
        try:
            img_req = urllib.request.Request(cover_url, headers={"User-Agent": _FIREFOX_UA})
            with urllib.request.urlopen(img_req, timeout=30) as img:
                data = img.read()
            cover_name = f"spotify-{ident}.jpg"
            (DOWNLOAD_DIR / cover_name).write_bytes(data)
        except Exception:
            log.warning("could not save Spotify cover art for %s", clean)
    card = {"title": title, "artist": "", "url": clean, "cover": cover_name}
    path = DOWNLOAD_DIR / f"spotify-{ident}.json"
    path.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("saved Spotify card for %s", clean)
    return path.resolve()


def _download_with_ytdlp(url: str) -> Path:
    """Download one URL with yt-dlp and return the saved file path."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    opts = {
        **_cookie_opts(),
        # Match the Firefox login's browser identity so sites accept the borrowed session.
        "http_headers": {"User-Agent": _FIREFOX_UA},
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


def process_media(url: str) -> Path:
    """Archive a link: yt-dlp first, then fallbacks for Reddit posts and photo posts."""
    url = resolve_share_link(url)
    if _is_spotify(url):
        return spotify_card(url)
    try:
        return _download_with_ytdlp(url)
    except Exception as exc:
        message = str(exc)
        if _is_reddit(url) and "Reddit API" in message:
            video = reddit_video_from_html(url)
            if video:
                return _download_with_ytdlp(video)
        if "/photo/" in url or "Unsupported URL" in message:
            return gallery_archive(url)
        raise


def _run(job_id: str, url: str) -> None:
    log.info("job %s started: %s", job_id, url)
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
