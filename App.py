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

app = Flask(__name__)

URL_REGEX = re.compile(r"https?://[^\s<>\"']+")
API_KEY = os.environ.get("API_KEY", "").strip()
MAX_FILESIZE_BYTES = 150 * 1024 * 1024  # 150 MB limit for Render Free tier
HAS_FFMPEG = shutil.which("ffmpeg") is not None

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
      max-width: 460px;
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
    input[type="url"], input[type="text"] {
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
    function setMode(mode) {
      selectedMode = mode;
      document.getElementById('videoMode').classList.toggle('active', mode === 'video');
      document.getElementById('audioMode').classList.toggle('active', mode === 'audio');
    }
    function startDownload() {
      const raw = document.getElementById('urlInput').value.trim();
      const status = document.getElementById('status');
      if (!raw) {
        status.className = 'status error';
        status.textContent = 'من فضلك الصق رابط الفيديو الأول.';
        return;
      }
      status.className = 'status ok';
      status.textContent = 'جاري تجهيز التحميل... قد يستغرق بضع ثوانٍ.';
      const target = `/api/download?url=${encodeURIComponent(raw)}&mode=${selectedMode}`;
      window.location.href = target;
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


def is_tiktok_url(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return "tiktok.com" in host


def download_tiktok_via_tikwm(url: str, mode: str) -> Response | None:
    """Reliable TikTok no-watermark fallback for cloud hosting IPs."""
    api_url = f"https://www.tikwm.com/api/?url={quote(url, safe='')}&hd=1"
    req = urllib.request.Request(
        api_url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if data.get("code") != 0 or not data.get("data"):
        return None

    item = data["data"]
    media_url = item.get("music") if mode == "audio" else (item.get("hdplay") or item.get("play"))
    if not media_url:
        return None

    title = item.get("title") or "tiktok_video"
    safe_title = re.sub(r"[^\w\s\-\u0600-\u06FF]", "", title).strip()[:60] or "tiktok_video"
    ext = "mp3" if mode == "audio" else "mp4"
    mime = "audio/mpeg" if mode == "audio" else "video/mp4"

    media_req = urllib.request.Request(
        media_url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    upstream = urllib.request.urlopen(media_req, timeout=60)
    content_length = upstream.headers.get("Content-Length")

    def stream_upstream():
        try:
            while True:
                chunk = upstream.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            upstream.close()

    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'{safe_title}.{ext}')}",
    }
    if content_length:
        headers["Content-Length"] = content_length
    return Response(stream_upstream(), mimetype=mime, headers=headers)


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
        "socket_timeout": 30,
    }
    if HAS_FFMPEG and mode != "audio":
        opts["merge_output_format"] = "mp4"
    return opts


@app.route("/")
def home():
    return render_template_string(HOME_HTML)


@app.route("/health")
def health():
    return jsonify({"status": "ok", "ffmpeg": HAS_FFMPEG})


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

    url = extract_url(raw)
    if not url:
        return jsonify({"error": "لم يتم العثور على رابط صحيح"}), 400

    # Fast no-watermark path for TikTok (avoids cloud IP blocks on Render)
    if is_tiktok_url(url):
        try:
            tikwm_resp = download_tiktok_via_tikwm(url, mode)
            if tikwm_resp is not None:
                return tikwm_resp
        except Exception:
            pass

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