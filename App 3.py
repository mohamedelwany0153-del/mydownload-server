import html
import json
import os
import re
import shutil
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.parse import quote

from flask import Flask, Response, jsonify, render_template_string, request
import yt_dlp

try:
    from curl_cffi import requests as curl_requests
except Exception:
    curl_requests = None

try:
    from yt_dlp.networking.impersonate import ImpersonateTarget
except Exception:
    ImpersonateTarget = None

app = Flask(__name__)

URL_REGEX = re.compile(r"https?://[^\s<>\"']+")
API_KEY = os.environ.get("API_KEY", "").strip()
MAX_FILESIZE_BYTES = 150 * 1024 * 1024  # 150 MB limit for Render Free tier
HAS_FFMPEG = shutil.which("ffmpeg") is not None

ALLOWED_PROXY_HOSTS = (
    "sc-cdn.net",
    "snapchat.com",
    "twimg.com",
    "tikwm.com",
    "tiktokcdn.com",
    "tiktokv.com",
)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
}

HOME_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MyDownload - تحميل الفيديوهات</title>
  <style>
    :root {
      --bg: #0b0f19;
      --card: #131a2a;
      --border: #222d44;
      --text: #f3f6fc;
      --muted: #93a1be;
      --accent: #3b82f6;
      --accent-hover: #2563eb;
      --success: #10b981;
      --danger: #ef4444;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Tahoma, sans-serif;
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .card {
      width: 100%;
      max-width: 480px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 24px;
      box-shadow: 0 20px 50px rgba(0,0,0,0.4);
    }
    h1 {
      font-size: 22px;
      margin-bottom: 6px;
      display: flex;
      align-items: center;
      gap: 8px;
    }
    p.sub {
      color: var(--muted);
      font-size: 14px;
      margin-bottom: 20px;
      line-height: 1.5;
    }
    input[type="text"] {
      width: 100%;
      padding: 14px 16px;
      border-radius: 12px;
      border: 1px solid var(--border);
      background: #0d1320;
      color: var(--text);
      font-size: 15px;
      outline: none;
      direction: ltr;
      text-align: left;
      margin-bottom: 14px;
    }
    input:focus { border-color: var(--accent); }
    .modes {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
      margin-bottom: 16px;
    }
    .mode-btn {
      padding: 12px;
      border-radius: 12px;
      border: 1px solid var(--border);
      background: #0d1320;
      color: var(--muted);
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      transition: 0.2s;
    }
    .mode-btn.active {
      border-color: var(--accent);
      background: rgba(59, 130, 246, 0.16);
      color: var(--text);
    }
    button.download-btn {
      width: 100%;
      padding: 14px;
      border: none;
      border-radius: 12px;
      background: var(--accent);
      color: #fff;
      font-size: 16px;
      font-weight: 700;
      cursor: pointer;
      transition: 0.2s;
    }
    button.download-btn:hover { background: var(--accent-hover); }
    button.download-btn:disabled { opacity: 0.6; cursor: not-allowed; }
    .status {
      margin-top: 14px;
      font-size: 13px;
      text-align: center;
      min-height: 20px;
      color: var(--muted);
    }
    .status.error { color: var(--danger); }
    .status.ok { color: var(--success); }
    .multi-box {
      display: none;
      margin-top: 16px;
      padding: 14px;
      border-radius: 14px;
      background: #0d1320;
      border: 1px solid var(--border);
    }
    .multi-title {
      font-size: 14px;
      font-weight: 700;
      margin-bottom: 12px;
      text-align: center;
    }
    .multi-actions {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
      margin-bottom: 12px;
    }
    .btn-all {
      padding: 11px;
      border: none;
      border-radius: 10px;
      background: var(--success);
      color: #fff;
      font-size: 14px;
      font-weight: 700;
      cursor: pointer;
    }
    .btn-one {
      padding: 11px;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: var(--card);
      color: var(--text);
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
    }
    .snap-grid {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      justify-content: center;
      max-height: 180px;
      overflow-y: auto;
    }
    .snap-chip {
      padding: 7px 12px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--card);
      color: var(--text);
      font-size: 13px;
      text-decoration: none;
      cursor: pointer;
    }
    .snap-chip:hover { border-color: var(--accent); }
    .badges {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 18px;
      justify-content: center;
    }
    .badge {
      font-size: 12px;
      color: var(--muted);
      background: #0d1320;
      border: 1px solid var(--border);
      padding: 4px 10px;
      border-radius: 999px;
    }
  </style>
</head>
<body>
  <div class="card">
    <h1>⬇️ MyDownload</h1>
    <p class="sub">حط رابط الفيديو من تويتر أو تيك توك أو سناب شات أو يوتيوب وحمّله مباشرة.</p>
    <input id="urlInput" type="text" placeholder="https://..." autocomplete="off" />
    <div class="modes">
      <button class="mode-btn active" id="videoMode" onclick="setMode('video')">🎬 فيديو (MP4)</button>
      <button class="mode-btn" id="audioMode" onclick="setMode('audio')">🎵 صوت فقط</button>
    </div>
    <button class="download-btn" id="dlBtn" onclick="startDownload()">تحميل الآن</button>
    <div class="status" id="status"></div>
    <div class="multi-box" id="multiBox">
      <div class="multi-title" id="multiTitle"></div>
      <div class="multi-actions">
        <button class="btn-all" id="btnAll" onclick="downloadAllSnaps()">تحميل الكل</button>
        <button class="btn-one" onclick="downloadFirstSnap()">واحدة فقط</button>
      </div>
      <div class="snap-grid" id="snapGrid"></div>
    </div>
    <div class="badges">
      <span class="badge">X / Twitter</span>
      <span class="badge">TikTok</span>
      <span class="badge">Snapchat</span>
      <span class="badge">YouTube</span>
      <span class="badge">Instagram</span>
    </div>
  </div>
  <script>
    let selectedMode = 'video';
    let currentItems = [];

    function setMode(mode) {
      selectedMode = mode;
      document.getElementById('videoMode').classList.toggle('active', mode === 'video');
      document.getElementById('audioMode').classList.toggle('active', mode === 'audio');
    }

    async function startDownload() {
      const raw = document.getElementById('urlInput').value.trim();
      const status = document.getElementById('status');
      const multiBox = document.getElementById('multiBox');
      const dlBtn = document.getElementById('dlBtn');
      multiBox.style.display = 'none';
      currentItems = [];

      if (!raw) {
        status.className = 'status error';
        status.textContent = 'من فضلك الصق رابط الفيديو الأول.';
        return;
      }

      if (raw.toLowerCase().includes('snapchat.com') && selectedMode === 'video') {
        dlBtn.disabled = true;
        status.className = 'status ok';
        status.textContent = 'جاري فحص السنابات في الرابط...';
        try {
          const res = await fetch(`/api/list?url=${encodeURIComponent(raw)}`);
          const data = await res.json();
          if (res.ok && data.items && data.items.length > 1) {
            currentItems = data.items;
            document.getElementById('multiTitle').textContent = `تم العثور على ${data.items.length} سنابات — اختار طريقة التحميل:`;
            document.getElementById('btnAll').textContent = `تحميل الكل (${data.items.length})`;
            const grid = document.getElementById('snapGrid');
            grid.innerHTML = '';
            data.items.forEach((item) => {
              const a = document.createElement('a');
              a.className = 'snap-chip';
              a.href = item.download_url;
              a.textContent = `سنابة ${item.index}`;
              grid.appendChild(a);
            });
            multiBox.style.display = 'block';
            status.textContent = '';
            dlBtn.disabled = false;
            return;
          }
        } catch (e) {
          // Fall back to direct download below
        }
        dlBtn.disabled = false;
      }

      status.className = 'status ok';
      status.textContent = 'جاري تجهيز التحميل... قد يستغرق بضع ثوانٍ.';
      window.location.href = `/api/download?url=${encodeURIComponent(raw)}&mode=${selectedMode}`;
    }

    function downloadFirstSnap() {
      if (!currentItems.length) return;
      document.getElementById('status').className = 'status ok';
      document.getElementById('status').textContent = 'جاري تحميل السنابة الأولى...';
      window.location.href = currentItems[0].download_url;
    }

    async function downloadAllSnaps() {
      if (!currentItems.length) return;
      const status = document.getElementById('status');
      status.className = 'status ok';
      for (let i = 0; i < currentItems.length; i++) {
        status.textContent = `جاري تحميل سنابة ${i + 1} من ${currentItems.length}...`;
        const a = document.createElement('a');
        a.href = currentItems[i].download_url;
        a.download = '';
        document.body.appendChild(a);
        a.click();
        a.remove();
        await new Promise((r) => setTimeout(r, 900));
      }
      status.textContent = `تم بدء تحميل كل السنابات (${currentItems.length}).`;
    }
  </script>
</body>
</html>
"""


def extract_url(raw_text: str) -> str | None:
    if not raw_text:
        return None
    match = URL_REGEX.search(raw_text.strip())
    return match.group(0) if match else None


def check_auth() -> bool:
    if not API_KEY:
        return True
    provided = request.args.get("key") or request.headers.get("X-API-Key", "")
    return provided == API_KEY


def http_get_text(url: str, timeout: int = 20, accept_json: bool = False) -> tuple[str, str]:
    """Fetch text/HTML using Chrome TLS impersonation (curl_cffi) with urllib fallback."""
    if curl_requests is not None:
        headers = {"Accept": "application/json"} if accept_json else {"Accept-Language": "en-US,en;q=0.9,ar;q=0.8"}
        resp = curl_requests.get(url, impersonate="chrome", headers=headers, allow_redirects=True, timeout=timeout)
        resp.raise_for_status()
        return resp.text, str(resp.url)

    headers = dict(BROWSER_HEADERS)
    if accept_json:
        headers["Accept"] = "application/json"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore"), resp.geturl()


def stream_remote_media(media_url: str, title: str, ext: str = "mp4", mime: str = "video/mp4") -> Response:
    safe_title = re.sub(r"[^\w\s\-\u0600-\u06FF]", "", title or "video").strip()[:60] or "video"

    if curl_requests is not None:
        resp = curl_requests.get(media_url, impersonate="chrome", stream=True, timeout=60)
        resp.raise_for_status()
        content_length = resp.headers.get("Content-Length")

        def curl_gen():
            try:
                for chunk in resp.iter_content(chunk_size=64 * 1024):
                    if chunk:
                        yield chunk
            finally:
                resp.close()

        headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'{safe_title}.{ext}')}"}
        if content_length:
            headers["Content-Length"] = content_length
        return Response(curl_gen(), mimetype=mime, headers=headers)

    media_req = urllib.request.Request(media_url, headers={"User-Agent": BROWSER_HEADERS["User-Agent"]})
    upstream = urllib.request.urlopen(media_req, timeout=60)
    content_length = upstream.headers.get("Content-Length")

    def generator():
        try:
            while True:
                chunk = upstream.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            upstream.close()

    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'{safe_title}.{ext}')}"}
    if content_length:
        headers["Content-Length"] = content_length
    return Response(generator(), mimetype=mime, headers=headers)


def is_tiktok_url(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return "tiktok.com" in host


def is_twitter_url(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(d in host for d in ("twitter.com", "x.com", "vxtwitter.com", "fxtwitter.com", "t.co"))


def is_snapchat_url(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return "snapchat.com" in host


def extract_snapchat_media_urls(url: str) -> list[dict]:
    """Extract all video/media URLs from a Snapchat Story, Profile, or Spotlight link."""
    page_html, _ = http_get_text(url, timeout=20)
    seen: set[str] = set()
    items: list[dict] = []

    skip_tokens = ("bitmoji", "avatar", "thumbnail", "preview", "icon", "logo", ".svg", "rs=100", "rs=200")

    def add_candidate(raw_url: str, media_type: str = "video"):
        clean = html.unescape(raw_url).replace("\\u002F", "/").replace("\\/", "/").replace("\\u0026", "&").strip()
        if not clean.startswith("http"):
            return
        lower = clean.lower()
        if any(tok in lower for tok in skip_tokens):
            return
        if not any(tok in lower for tok in ("sc-cdn.net", ".mp4", "/d/", "/v/")):
            return
        dedupe_key = clean.split("?")[0]
        if dedupe_key in seen:
            return
        seen.add(dedupe_key)
        is_img = any(lower.endswith(e) for e in (".jpg", ".jpeg", ".png", ".webp"))
        mtype = "image" if is_img else media_type
        items.append({"url": clean, "type": mtype, "ext": "jpg" if mtype == "image" else "mp4"})

    # 1. Parse __NEXT_DATA__ JSON for full Story / Spotlight snap lists
    next_match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page_html, re.DOTALL)
    if next_match:
        try:
            next_data = json.loads(next_match.group(1))

            def walk(obj):
                if isinstance(obj, dict):
                    snap_urls = obj.get("snapUrls")
                    if isinstance(snap_urls, dict) and isinstance(snap_urls.get("mediaUrl"), str):
                        snap_type = obj.get("snapMediaType")
                        mtype = "image" if snap_type == 0 else "video"
                        add_candidate(snap_urls["mediaUrl"], mtype)
                    if isinstance(obj.get("mediaUrl"), str):
                        add_candidate(obj["mediaUrl"], "video")
                    for v in obj.values():
                        walk(v)
                elif isinstance(obj, list):
                    for elem in obj:
                        walk(elem)

            walk(next_data)
        except Exception:
            pass

    # 2. Fallback regex patterns for JSON-LD / OG tags / direct sc-cdn links
    if not items:
        for pattern in (
            r'"contentUrl"\s*:\s*"(https?://[^"]+)"',
            r'"mediaUrl"\s*:\s*"(https?://[^"]+)"',
            r'property="og:video(?::secure_url)?"\s+content="(https?://[^"]+)"',
            r'content="(https?://[^"]+)"\s+property="og:video(?::secure_url)?"',
            r'(https://cf-st\.sc-cdn\.net/[^"\'\s<>]+\.mp4[^"\'\s<>]*)',
            r'(https://cf-st\.sc-cdn\.net/d/[^"\'\s<>]+)',
        ):
            for found in re.findall(pattern, page_html):
                add_candidate(found, "video")

    return items


def download_tiktok_via_tikwm(url: str, mode: str) -> Response | None:
    """Reliable TikTok no-watermark downloader for cloud hosting IPs."""
    api_url = f"https://www.tikwm.com/api/?url={quote(url, safe='')}&hd=1"
    body, _ = http_get_text(api_url, timeout=20, accept_json=True)
    data = json.loads(body)

    if data.get("code") != 0 or not data.get("data"):
        return None

    item = data["data"]
    media_url = item.get("music") if mode == "audio" else (item.get("hdplay") or item.get("play"))
    if not media_url:
        return None

    ext = "mp3" if mode == "audio" else "mp4"
    mime = "audio/mpeg" if mode == "audio" else "video/mp4"
    return stream_remote_media(media_url, item.get("title") or "tiktok_video", ext=ext, mime=mime)


def download_twitter_via_api(url: str) -> Response | None:
    """Fast, reliable X / Twitter video downloader using FxTwitter & VxTwitter APIs."""
    final_url = url
    if "t.co" in urllib.parse.urlparse(url).netloc.lower():
        try:
            _, final_url = http_get_text(url, timeout=15)
        except Exception:
            pass

    match = re.search(r"/status/(\d+)", final_url)
    if not match:
        return None
    tweet_id = match.group(1)

    try:
        body, _ = http_get_text(f"https://api.fxtwitter.com/i/status/{tweet_id}", timeout=15, accept_json=True)
        data = json.loads(body)
        tweet = data.get("tweet") or {}
        videos = (tweet.get("media") or {}).get("videos") or []
        if videos and videos[0].get("url"):
            title = tweet.get("text") or f"twitter_{tweet_id}"
            return stream_remote_media(videos[0]["url"], title, ext="mp4", mime="video/mp4")
    except Exception:
        pass

    try:
        body, _ = http_get_text(f"https://api.vxtwitter.com/i/status/{tweet_id}", timeout=15, accept_json=True)
        data = json.loads(body)
        for item in data.get("media_extended") or []:
            if item.get("type") in ("video", "gif") and item.get("url"):
                title = data.get("text") or f"twitter_{tweet_id}"
                return stream_remote_media(item["url"], title, ext="mp4", mime="video/mp4")
    except Exception:
        pass

    return None


def download_snapchat_direct(url: str, index: int = 1) -> Response | None:
    """Direct Snapchat Story/Spotlight downloader (supports picking a specific snap index)."""
    items = extract_snapchat_media_urls(url)
    if not items:
        return None
    pos = max(0, min(index - 1, len(items) - 1))
    chosen = items[pos]
    mime = "image/jpeg" if chosen["type"] == "image" else "video/mp4"
    return stream_remote_media(chosen["url"], f"snapchat_{pos + 1}", ext=chosen["ext"], mime=mime)


def build_ydl_opts(tmpdir: str, mode: str) -> dict:
    if mode == "audio":
        fmt = "bestaudio[ext=m4a]/bestaudio/best"
    elif HAS_FFMPEG:
        fmt = "bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]/best"
    else:
        fmt = "best[ext=mp4][vcodec!=none][acodec!=none]/best[ext=mp4]/best"

    opts = {
        "format": fmt,
        "outtmpl": os.path.join(tmpdir, "media.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": MAX_FILESIZE_BYTES,
        "socket_timeout": 25,
    }
    if HAS_FFMPEG and mode != "audio":
        opts["merge_output_format"] = "mp4"
    if curl_requests is not None and ImpersonateTarget is not None:
        try:
            opts["impersonate"] = ImpersonateTarget("chrome")
        except Exception:
            pass
    return opts


@app.route("/")
def home():
    return render_template_string(HOME_HTML)


@app.route("/health")
def health():
    return jsonify({"status": "ok", "ffmpeg": HAS_FFMPEG, "curl_cffi": curl_requests is not None})


@app.route("/api/proxy")
def proxy_media():
    if not check_auth():
        return jsonify({"error": "Unauthorized"}), 401

    media_url = request.args.get("media", "").strip()
    ext = request.args.get("ext", "mp4").strip().lower()
    name = request.args.get("name", "snap").strip()
    if ext not in ("mp4", "jpg", "jpeg", "png", "mp3", "m4a"):
        ext = "mp4"

    host = urllib.parse.urlparse(media_url).netloc.lower()
    if not media_url.startswith("http") or not any(h in host for h in ALLOWED_PROXY_HOSTS):
        return jsonify({"error": "رابط غير مسموح به"}), 400

    mime_map = {
        "mp4": "video/mp4",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
    }
    try:
        return stream_remote_media(media_url, name, ext=ext, mime=mime_map.get(ext, "video/mp4"))
    except Exception as exc:
        return jsonify({"error": f"فشل التحميل: {exc}"}), 400


@app.route("/api/list", methods=["GET", "POST"])
def list_media():
    """Return all downloadable snaps/items for a link (for 'All vs One' in Web UI & iOS Shortcuts)."""
    if not check_auth():
        return jsonify({"error": "Unauthorized"}), 401

    payload = request.get_json(silent=True) or {}
    raw = request.args.get("url") or payload.get("url") or ""
    url = extract_url(raw)
    if not url:
        return jsonify({"error": "لم يتم العثور على رابط صحيح"}), 400

    base = request.host_url.rstrip("/")
    key_q = f"&key={quote(API_KEY)}" if API_KEY else ""

    if is_snapchat_url(url):
        try:
            snaps = extract_snapchat_media_urls(url)
            out = []
            for idx, item in enumerate(snaps, start=1):
                dl_url = (
                    f"{base}/api/proxy?media={quote(item['url'], safe='')}"
                    f"&ext={item['ext']}&name=snap_{idx}{key_q}"
                )
                out.append({"index": idx, "type": item["type"], "download_url": dl_url})
            return jsonify({"count": len(out), "items": out, "urls": [x["download_url"] for x in out]})
        except Exception as exc:
            return jsonify({"error": f"تعذر قراءة سناب شات: {exc}"}), 400

    single_url = f"{base}/api/download?mode=video&url={quote(url, safe='')}{key_q}"
    return jsonify({"count": 1, "items": [{"index": 1, "type": "video", "download_url": single_url}], "urls": [single_url]})


@app.route("/api/info", methods=["GET", "POST"])
def media_info():
    if not check_auth():
        return jsonify({"error": "Unauthorized"}), 401

    raw = request.args.get("url") or (request.get_json(silent=True) or {}).get("url") or ""
    url = extract_url(raw)
    if not url:
        return jsonify({"error": "لم يتم العثور على رابط صحيح"}), 400

    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True}) as ydl:
            info = ydl.extract_info(url, download=False)
        return jsonify(
            {
                "title": info.get("title", "video"),
                "extractor": info.get("extractor_key", ""),
                "duration": info.get("duration"),
                "thumbnail": info.get("thumbnail"),
            }
        )
    except Exception as exc:
        return jsonify({"error": f"تعذر قراءة الرابط: {exc}"}), 400


@app.route("/api/download", methods=["GET", "POST"])
def download_media():
    if not check_auth():
        return jsonify({"error": "Unauthorized"}), 401

    payload = request.get_json(silent=True) or {}
    raw = request.args.get("url") or payload.get("url") or ""
    mode = (request.args.get("mode") or payload.get("mode") or "video").lower()
    if mode not in ("video", "audio"):
        mode = "video"

    try:
        snap_index = int(request.args.get("index") or payload.get("index") or 1)
    except ValueError:
        snap_index = 1

    url = extract_url(raw)
    if not url:
        return jsonify({"error": "لم يتم العثور على رابط صحيح"}), 400

    # 1. TikTok fast no-watermark path
    if is_tiktok_url(url):
        try:
            resp = download_tiktok_via_tikwm(url, mode)
            if resp is not None:
                return resp
        except Exception:
            pass

    # 2. Twitter / X fast path
    if is_twitter_url(url) and mode == "video":
        try:
            resp = download_twitter_via_api(url)
            if resp is not None:
                return resp
        except Exception:
            pass

    # 3. Snapchat Spotlight / Public Story direct path (with Chrome TLS impersonation)
    if is_snapchat_url(url) and mode == "video":
        try:
            resp = download_snapchat_direct(url, index=snap_index)
            if resp is not None:
                return resp
        except Exception:
            pass

    # 4. Universal yt-dlp path (YouTube, Instagram, Facebook, Reddit, etc.)
    tmpdir = tempfile.mkdtemp(prefix="mydl_")
    try:
        opts = build_ydl_opts(tmpdir, mode)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            title = info.get("title") or "video"

        files = [p for p in Path(tmpdir).iterdir() if p.is_file()]
        if not files:
            shutil.rmtree(tmpdir, ignore_errors=True)
            return jsonify({"error": "لم يتم العثور على ملف بعد التحميل"}), 500

        media_file = max(files, key=lambda p: p.stat().st_size)
        ext = media_file.suffix.lstrip(".") or ("m4a" if mode == "audio" else "mp4")
        safe_title = re.sub(r"[^\w\s\-\u0600-\u06FF]", "", title).strip()[:60] or "video"
        filename = f"{safe_title}.{ext}"
        mime = "audio/mp4" if mode == "audio" else "video/mp4"
        file_size = media_file.stat().st_size

        def stream_and_cleanup():
            try:
                with open(media_file, "rb") as fh:
                    while True:
                        chunk = fh.read(64 * 1024)
                        if not chunk:
                            break
                        yield chunk
            finally:
                shutil.rmtree(tmpdir, ignore_errors=True)

        headers = {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Content-Length": str(file_size),
        }
        return Response(stream_and_cleanup(), mimetype=mime, headers=headers)

    except Exception as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return jsonify({"error": f"فشل التحميل: {exc}"}), 400


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)