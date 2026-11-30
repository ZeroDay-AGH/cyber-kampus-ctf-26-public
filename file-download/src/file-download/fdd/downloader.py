import os
import time
import urllib.error
import urllib.request
from .config import DEFAULT_DIR, TIMEOUT, USER_AGENT
from . import progress

CHUNK = 1 << 16


def filename_from_url(url):
    return os.path.basename(url.split("?")[0]) or "download.bin"


def _fetch(url, dest, resume, show_progress):
    headers = {"User-Agent": USER_AGENT}
    mode = "wb"
    have = 0
    if resume and os.path.exists(dest):
        have = os.path.getsize(dest)
        headers["Range"] = f"bytes={have}-"
        mode = "ab"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r, open(dest, mode) as f:
        if mode == "ab" and r.status != 206:
            f.seek(0)
            f.truncate()
            have = 0
        total = int(r.headers.get("Content-Length", 0)) + have
        done = have
        while True:
            chunk = r.read(CHUNK)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if show_progress:
                progress.show(done, total)


def download(url, dest_dir=DEFAULT_DIR, resume=True, retries=3, show_progress=True):
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, filename_from_url(url))
    for attempt in range(retries + 1):
        try:
            _fetch(url, dest, resume, show_progress)
            return dest
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries:
                raise
            time.sleep(2 ** attempt)
