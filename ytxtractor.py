#!/usr/bin/env python3
"""Download videos from YouTube (regular videos and Shorts)."""

import argparse
import hashlib
import html as html_lib
import http.cookiejar
import json
import os
import re
import shutil
import sqlite3
import string
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

__version__ = "1.0.0"

for _ca_bundle in ("/etc/ssl/cert.pem", "/etc/pki/tls/certs/ca-bundle.crt"):
    if "SSL_CERT_FILE" not in os.environ and Path(_ca_bundle).exists():
        os.environ["SSL_CERT_FILE"] = _ca_bundle
        break

URL_RE = re.compile(
    r"https?://(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)/[^\s<>\"']+",
    re.IGNORECASE,
)
BARE_URL_RE = re.compile(
    r"^(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)/",
    re.IGNORECASE,
)
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTDIR = SCRIPT_DIR / "downloads"
TRAILING_JUNK = ".,;:!?)]}>\"'"
DEFAULT_TEMPLATE = "{username} - {id} [{title}]"
TEMPLATE_FIELDS = (
    "username",
    "id",
    "title",
    "date",
    "width",
    "height",
    "ext",
    "type",
)
VIDEO_FORMATS = ("mp4", "mkv", "webm", "mov", "avi")
ALL_FORMATS = VIDEO_FORMATS + ("mp3",)
YOUTUBE_ALLOWED_DOMAINS = ("youtube.com",)
MEDIA_ALLOWED_DOMAINS = ("googlevideo.com", "youtube.com")
COOKIE_ALLOWED_DOMAINS = ("youtube.com", "google.com")
VIDEO_CODEC_ARGS = {
    "mp4": ["-c:v", "libx264", "-preset", "medium", "-crf", "23", "-c:a", "aac", "-b:a", "128k"],
    "mkv": ["-c:v", "libx264", "-preset", "medium", "-crf", "23", "-c:a", "aac", "-b:a", "128k"],
    "webm": ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-c:a", "libopus"],
    "mov": ["-c:v", "libx264", "-preset", "medium", "-crf", "23", "-c:a", "aac", "-b:a", "128k"],
    "avi": ["-c:v", "mpeg4", "-q:v", "3", "-c:a", "mp3"],
}
MAX_RATE_LIMIT_WAIT = 120
SETTING_DEFAULTS = {
    "output": DEFAULT_OUTDIR,
    "quality": None,
    "format": None,
    "audio_only": False,
    "min_size": None,
    "template": DEFAULT_TEMPLATE,
    "skip_existing": False,
    "dry_run": False,
    "jobs": 4,
    "proxy": None,
    "cookie": None,
    "cookie_file": None,
    "cookies_from_browser": None,
    "manifest": None,
    "json": False,
    "retries": 3,
    "limit": 20,
}

BANNER_LINES = [
    "██╗   ██╗████████╗      ██╗  ██╗████████╗██████╗  █████╗  ██████╗████████╗ ██████╗ ██████╗ ",
    "╚██╗ ██╔╝╚══██╔══╝      ╚██╗██╔╝╚══██╔══╝██╔══██╗██╔══██╗██╔════╝╚══██╔══╝██╔═══██╗██╔══██╗",
    " ╚████╔╝    ██║   █████╗ ╚███╔╝    ██║   ██████╔╝███████║██║        ██║   ██║   ██║██████╔╝",
    "  ╚██╔╝     ██║   ╚════╝ ██╔██╗    ██║   ██╔══██╗██╔══██║██║        ██║   ██║   ██║██╔══██╗",
    "   ██║      ██║         ██╔╝ ██╗   ██║   ██║  ██║██║  ██║╚██████╗   ██║   ╚██████╔╝██║  ██║",
    "   ╚═╝      ╚═╝         ╚═╝  ╚═╝   ╚═╝   ╚═╝  ╚═╝╚═╝  ╚═╝ ╚═════╝   ╚═╝    ╚═════╝ ╚═╝  ╚═╝",
]
# Fallback for terminals too narrow for the full banner
BANNER_COMPACT_LINES = [
    "█   █ █████       █   █ █████ ████   ███   ████ █████  ███  ████ ",
    "█   █   █          █ █    █   █   █ █   █ █       █   █   █ █   █",
    " ███    █    ███    █     █   ████  █████ █       █   █   █ ████ ",
    "  █     █          █ █    █   █  █  █   █ █       █   █   █ █  █ ",
    "  █     █         █   █   █   █   █ █   █  ████   █    ███  █   █",
]
BANNER_COLOR_GRADIENT = [209, 203, 196, 197, 161, 125]

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
REQUEST_HEADERS = {
    "User-Agent": BROWSER_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "identity",
    "Connection": "close",
}

INNERTUBE_PLAYER_URL = "https://www.youtube.com/youtubei/v1/player"
INNERTUBE_CLIENTS = {
    "visionos": {
        "client_name": "VISIONOS",
        "client_version": "1.02",
        "client_id": 101,
        "user_agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15"
        ),
        "context": {
            "clientName": "VISIONOS",
            "clientVersion": "1.02",
            "deviceMake": "Apple",
            "deviceModel": "RealityDevice17,1",
            "osName": "visionOS",
            "osVersion": "26.5.23O471",
            "hl": "en",
            "gl": "US",
        },
    },
    "ios_producer": {
        "client_name": "IOS_PRODUCER",
        "client_version": "0.147.945",
        "client_id": 92,
        "user_agent": (
            "com.google.ios.youtubeproducer/0.147.945 "
            "(iPhone16,2; U; CPU iOS 18_3_2 like Mac OS X;)"
        ),
        "context": {
            "clientName": "IOS_PRODUCER",
            "clientVersion": "0.147.945",
            "deviceMake": "Apple",
            "deviceModel": "iPhone16,2",
            "osName": "iPhone",
            "osVersion": "18.3.2.22D82",
            "hl": "en",
            "gl": "US",
        },
    },
    "android_vr": {
        "client_name": "ANDROID_VR",
        "client_version": "1.62.27",
        "client_id": 28,
        "user_agent": (
            "com.google.android.apps.youtube.vr.oculus/1.62.27 "
            "(Linux; U; Android 12; en_US; Quest 3 Build/SQ3A.220605.009.A1) gzip"
        ),
        "context": {
            "clientName": "ANDROID_VR",
            "clientVersion": "1.62.27",
            "deviceMake": "Oculus",
            "deviceModel": "Quest 3",
            "androidSdkVersion": 32,
            "osName": "Android",
            "osVersion": "12",
            "hl": "en",
            "gl": "US",
        },
    },
    "android": {
        "client_name": "ANDROID",
        "client_version": "21.26.364",
        "client_id": 3,
        "user_agent": "com.google.android.youtube/21.26.364 (Linux; U; Android 11) gzip",
        "context": {
            "clientName": "ANDROID",
            "clientVersion": "21.26.364",
            "androidSdkVersion": 30,
            "osName": "Android",
            "osVersion": "11",
            "hl": "en",
            "gl": "US",
        },
    },
}
PRIMARY_CLIENTS = ("visionos", "ios_producer", "android_vr", "android")
PROGRESSIVE_CLIENTS = ("android", "android_vr")


class YTError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def paint(color_code: int, text: str) -> str:
    return f"\033[38;5;{color_code}m{text}\033[0m"


def _is_allowed_host(host, domains) -> bool:
    if not isinstance(host, str) or not host:
        return False
    host = host.lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def _is_allowed_media_url(url) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
        hostname = parts.hostname
        username = parts.username
        password = parts.password
    except ValueError:
        return False
    if parts.scheme.lower() != "https" or username is not None or password is not None:
        return False
    return _is_allowed_host(hostname, MEDIA_ALLOWED_DOMAINS)


def _require_media_url(url) -> str:
    if not _is_allowed_media_url(url):
        raise YTError("refusing media URL outside YouTube/Google hosts or without HTTPS")
    return url


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _is_valid_video_id(value) -> bool:
    return isinstance(value, str) and bool(VIDEO_ID_RE.fullmatch(value))


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    def __init__(self, domains, strip_sensitive: bool = False):
        super().__init__()
        self.domains = domains
        self.strip_sensitive = strip_sensitive

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            parts = urllib.parse.urlsplit(newurl)
            hostname = parts.hostname
        except ValueError:
            raise urllib.error.URLError("refusing malformed redirect") from None
        if parts.scheme.lower() != "https" or not _is_allowed_host(
            hostname, self.domains
        ):
            raise urllib.error.URLError("refusing redirect outside allowed hosts")
        new_request = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_request is not None and self.strip_sensitive:
            old_host = urllib.parse.urlsplit(req.full_url).hostname or ""
            if old_host.lower() != (hostname or "").lower():
                for name in list(new_request.headers):
                    if name.lower() in ("cookie", "authorization", "proxy-authorization"):
                        del new_request.headers[name]
        return new_request


def print_banner() -> None:
    lines = BANNER_LINES
    if shutil.get_terminal_size().columns < len(BANNER_LINES[0]):
        lines = BANNER_COMPACT_LINES
    print()
    for line, color_code in zip(lines, BANNER_COLOR_GRADIENT):
        print(paint(color_code, line))
    print(paint(245, "  YouTube video downloader"))
    print()


def extract_urls(text: str) -> list[str]:
    return [m.group(0).rstrip(TRAILING_JUNK) for m in URL_RE.finditer(text)]


def _parse_url_parts(url: str):
    url = url.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        if BARE_URL_RE.match(url):
            url = "https://" + url
        else:
            raise YTError("not a YouTube URL")
    try:
        parts = urllib.parse.urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        raise YTError("not a YouTube URL") from None
    if not _is_allowed_host(host, ("youtube.com", "youtu.be")):
        raise YTError("not a YouTube URL")
    return parts


def extract_video_id(url: str) -> str:
    parts = _parse_url_parts(url)
    host = (parts.hostname or "").lower()
    candidate = ""
    if host == "youtu.be" or host.endswith(".youtu.be"):
        segments = [segment for segment in parts.path.split("/") if segment]
        candidate = segments[0] if segments else ""
    else:
        segments = [segment for segment in parts.path.split("/") if segment]
        if segments and segments[0] == "watch":
            candidate = urllib.parse.parse_qs(parts.query).get("v", [""])[0]
        elif segments and segments[0] in ("shorts", "embed", "live", "v", "e"):
            candidate = segments[1] if len(segments) > 1 else ""
        else:
            candidate = urllib.parse.parse_qs(parts.query).get("v", [""])[0]
    if not _is_valid_video_id(candidate):
        raise YTError("no YouTube video ID found in URL")
    return candidate


def is_shorts_url(url: str) -> bool:
    try:
        parts = _parse_url_parts(url)
    except YTError:
        return False
    return "/shorts/" in (parts.path or "").lower()


def normalize_url(url: str) -> str:
    video_id = extract_video_id(url)
    if is_shorts_url(url):
        return f"https://www.youtube.com/shorts/{video_id}"
    return f"https://www.youtube.com/watch?v={video_id}"


def collect_urls(args: list[str]) -> list[str]:
    raw = list(args)
    if not raw:
        if sys.stdin.isatty():
            return []
        raw = [sys.stdin.read()]
    urls = []
    for chunk in raw:
        found = extract_urls(chunk)
        if not found:
            for token in chunk.split():
                if BARE_URL_RE.match(token):
                    found.append("https://" + token.rstrip(TRAILING_JUNK))
        urls.extend(found)
    seen = set()
    unique = []
    for url in urls:
        try:
            normalized = normalize_url(url)
            video_id = extract_video_id(normalized)
        except YTError:
            continue
        if video_id not in seen:
            seen.add(video_id)
            unique.append(normalized)
    return unique


def format_bytes(n: float) -> str:
    if n < 1024:
        return f"{int(n)}B"
    for unit in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or unit == "GB":
            return f"{n:.1f}{unit}"
    return f"{n:.1f}GB"


def format_duration(seconds) -> str:
    seconds = max(_as_int(seconds), 0)
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def clean_title(text: str) -> str:
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    text = html_lib.unescape(text)
    text = re.sub(r"\s+https?://\S+", "", text)
    text = re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]+", " ", text)
    text = re.sub(r"[\\/:*?\"<>|]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:80]


def format_wait(seconds: int) -> str:
    seconds = max(int(seconds), 0)
    if seconds >= 3600:
        hours, rem = divmod(seconds, 3600)
        minutes = rem // 60
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    if seconds >= 60:
        minutes, secs = divmod(seconds, 60)
        return f"{minutes}m {secs}s"
    return f"{seconds}s"


def _retry_after_seconds(headers) -> int:
    value = headers.get("Retry-After") if headers else None
    if not value:
        return 0
    try:
        wait = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 0
    return wait if wait > 0 else 0


def rate_limit_message(headers) -> str:
    wait = _retry_after_seconds(headers)
    if wait > 0:
        return f"rate limited by YouTube — try again in {format_wait(wait)}"
    return "rate limited by YouTube — wait a bit and try again"


def rate_limit_delay(headers, attempt=0) -> int:
    wait = _retry_after_seconds(headers)
    if wait > 0:
        return wait
    return min(2 ** min(attempt, 5), 30)


def load_cookie_file(path) -> str:
    try:
        text = Path(path).expanduser().read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise YTError(f"could not read cookie file: {exc}") from None
    cookies = {}
    now = time.time()
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _flag, _path, _secure, expiry, name, value = parts[:7]
        if len(parts) > 7:
            value = "\t".join(parts[6:])
        host = domain.lstrip(".").lower()
        if not _is_allowed_host(host, COOKIE_ALLOWED_DOMAINS):
            continue
        try:
            expires = float(expiry or 0)
        except ValueError:
            expires = 0
        if expires and expires < now:
            continue
        if name:
            cookies[name] = value
    if not cookies:
        raise YTError("no YouTube/Google cookies found in cookie file")
    return "; ".join(f"{name}={value}" for name, value in cookies.items())


def _browser_db_paths(browser: str) -> list[Path]:
    home = Path.home()
    if browser == "firefox":
        if sys.platform == "darwin":
            roots = [home / "Library/Application Support/Firefox/Profiles"]
        elif sys.platform.startswith("win"):
            appdata = Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
            roots = [appdata / "Mozilla/Firefox/Profiles"]
        else:
            roots = [
                home / ".mozilla/firefox",
                home / "snap/firefox/common/.mozilla/firefox",
            ]
        paths = []
        for root in roots:
            if root.exists():
                paths.extend(root.glob("*/cookies.sqlite"))
    else:
        names = {
            "chrome": {
                "darwin": ["Google/Chrome"],
                "win": ["Google/Chrome/User Data"],
                "linux": ["google-chrome"],
            },
            "chromium": {
                "darwin": ["Chromium"],
                "win": ["Chromium/User Data"],
                "linux": ["chromium"],
            },
            "brave": {
                "darwin": ["BraveSoftware/Brave-Browser"],
                "win": ["BraveSoftware/Brave-Browser/User Data"],
                "linux": ["BraveSoftware/Brave-Browser"],
            },
            "edge": {
                "darwin": ["Microsoft Edge"],
                "win": ["Microsoft/Edge/User Data"],
                "linux": ["microsoft-edge"],
            },
        }
        if sys.platform == "darwin":
            bases = [
                home / "Library/Application Support" / name
                for name in names[browser]["darwin"]
            ]
        elif sys.platform.startswith("win"):
            local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local")
            bases = [local / name for name in names[browser]["win"]]
        else:
            bases = [home / ".config" / name for name in names[browser]["linux"]]
        paths = []
        for base in bases:
            if not base.exists():
                continue
            paths.extend(p for p in base.glob("*/Network/Cookies") if p.is_file())
            paths.extend(p for p in base.glob("*/Cookies") if p.is_file())
            direct = base / "Cookies"
            if direct.is_file():
                paths.append(direct)
    unique = {}
    for path in paths:
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        unique[str(path)] = (mtime, path)
    return [path for _, path in sorted(unique.values(), key=lambda item: item[0], reverse=True)]


def _read_sqlite_rows(db_path: Path, query: str):
    with tempfile.TemporaryDirectory() as tmpdir:
        copy = Path(tmpdir) / db_path.name
        try:
            shutil.copy2(db_path, copy)
            for suffix in ("-wal", "-shm"):
                side = Path(str(db_path) + suffix)
                if side.exists():
                    shutil.copy2(side, Path(str(copy) + suffix))
        except OSError as exc:
            raise YTError(f"could not read browser cookies: {exc}") from None
        try:
            conn = sqlite3.connect(str(copy))
            try:
                return conn.execute(query).fetchall()
            finally:
                conn.close()
        except sqlite3.Error as exc:
            raise YTError(f"could not read browser cookies: {exc}") from None


def _chromium_cookie_key(browser: str):
    if sys.platform == "darwin":
        services = {
            "chrome": "Chrome Safe Storage",
            "chromium": "Chromium Safe Storage",
            "brave": "Brave Safe Storage",
            "edge": "Microsoft Edge Safe Storage",
        }
        try:
            result = subprocess.run(
                ["security", "find-generic-password", "-w", "-s", services[browser]],
                capture_output=True,
                text=True,
            )
        except OSError as exc:
            raise YTError(f"could not access keychain: {exc}") from None
        if result.returncode != 0 or not result.stdout.strip():
            raise YTError("could not read browser cookie key; use --cookie-file")
        return result.stdout.strip().encode(), 1003
    if sys.platform.startswith("linux"):
        app = {
            "chrome": "chrome",
            "chromium": "chromium",
            "brave": "brave",
            "edge": "microsoft-edge",
        }.get(browser)
        if app and shutil.which("secret-tool"):
            try:
                result = subprocess.run(
                    ["secret-tool", "lookup", "application", app],
                    capture_output=True,
                    text=True,
                )
            except OSError:
                result = None
            if result is not None and result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip().encode(), 1
        return b"peanuts", 1
    raise YTError("could not decrypt browser cookies on this platform; use --cookie-file")


def _decrypt_chromium_cookie(data: bytes, host: str, browser: str) -> str:
    if not data:
        return ""
    if not data.startswith((b"v10", b"v11")):
        raise YTError("unsupported encrypted browser cookie format; use --cookie-file")
    password, iterations = _chromium_cookie_key(browser)
    key = hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", iterations, 16)
    try:
        result = subprocess.run(
            [
                "openssl",
                "enc",
                "-d",
                "-aes-128-cbc",
                "-K",
                key.hex(),
                "-iv",
                (b" " * 16).hex(),
                "-nosalt",
            ],
            input=data[3:],
            capture_output=True,
        )
    except OSError as exc:
        raise YTError(f"openssl is required to decrypt browser cookies: {exc}") from None
    if result.returncode != 0:
        raise YTError("could not decrypt browser cookies; use --cookie-file")
    plain = result.stdout
    host_hash = hashlib.sha256(host.encode("utf-8")).digest()
    if len(plain) > 32 and plain[:32] == host_hash:
        plain = plain[32:]
    return plain.decode("utf-8", "replace")


def cookies_from_browser(browser: str) -> str:
    browser = browser.strip().lower()
    if browser not in ("firefox", "chrome", "chromium", "brave", "edge"):
        raise YTError(f"unsupported browser: {browser}")
    paths = _browser_db_paths(browser)
    if not paths:
        raise YTError(f"could not find {browser} cookie database")
    now = time.time()
    cookies = {}
    if browser == "firefox":
        rows = _read_sqlite_rows(
            paths[0],
            "SELECT host, name, value, expiry FROM moz_cookies "
            "WHERE host LIKE '%youtube.com%' OR host LIKE '%google.com%'",
        )
        for host, name, value, expiry in rows:
            if not name or value in (None, ""):
                continue
            if not _is_allowed_host(str(host or "").lstrip("."), COOKIE_ALLOWED_DOMAINS):
                continue
            try:
                if expiry and float(expiry) < now:
                    continue
            except (TypeError, ValueError, OverflowError):
                pass
            cookies[str(name)] = str(value)
    else:
        rows = _read_sqlite_rows(
            paths[0],
            "SELECT host_key, name, value, encrypted_value, expires_utc FROM cookies "
            "WHERE host_key LIKE '%youtube.com%' OR host_key LIKE '%google.com%'",
        )
        for host, name, value, encrypted, expires in rows:
            if not name:
                continue
            if not _is_allowed_host(str(host or "").lstrip("."), COOKIE_ALLOWED_DOMAINS):
                continue
            try:
                if expires and float(expires) / 1_000_000 - 11644473600 < now:
                    continue
            except (TypeError, ValueError, OverflowError):
                pass
            if value:
                cookies[str(name)] = str(value)
            elif encrypted:
                if isinstance(encrypted, str):
                    encrypted = encrypted.encode()
                try:
                    cookies[str(name)] = _decrypt_chromium_cookie(
                        bytes(encrypted), str(host), browser
                    )
                except YTError:
                    continue
    if not cookies:
        raise YTError(f"no YouTube/Google cookies found in {browser}")
    return "; ".join(f"{name}={value}" for name, value in cookies.items())


def _parse_mime(mime):
    if not isinstance(mime, str):
        return "", [], ""
    parts = [part.strip() for part in mime.split(";")]
    main = parts[0].strip().lower()
    container = main.split("/", 1)[1] if "/" in main else ""
    codecs = []
    for part in parts[1:]:
        if part.lower().startswith("codecs="):
            raw = part.split("=", 1)[1].strip().strip('"')
            codecs = [codec.strip() for codec in raw.split(",") if codec.strip()]
    return main, codecs, container


def _quality_value(label, width, height):
    if isinstance(label, str):
        match = re.match(r"(\d{2,4})p", label.strip().lower())
        if match:
            return int(match.group(1))
    if width and height:
        return min(width, height)
    return height or 0


def _video_codec_rank(vcodec, ext):
    codec = (vcodec or "").lower()
    if codec.startswith(("avc1", "avc3", "h264")):
        return 3
    if codec.startswith("av01"):
        return 2
    if codec.startswith(("vp9", "vp09", "vp8")):
        return 1
    if not codec:
        return 1 if ext == "mp4" else 0
    return 0


def _audio_codec_rank(acodec):
    codec = (acodec or "").lower()
    if codec.startswith(("mp4a", "aac")):
        return 2
    if codec.startswith(("opus", "vorbis")):
        return 1
    return 0


def _parse_format_entry(raw, user_agent, kind):
    if not isinstance(raw, dict):
        return None
    url = raw.get("url")
    if not isinstance(url, str) or not _is_allowed_media_url(url):
        return None
    mime, codecs, container = _parse_mime(raw.get("mimeType"))
    width = max(_as_int(raw.get("width")), 0)
    height = max(_as_int(raw.get("height")), 0)
    bitrate = max(_as_int(raw.get("bitrate")), 0)
    fps = max(_as_int(raw.get("fps")), 0)
    content_length = max(_as_int(raw.get("contentLength")), 0)
    quality_label = raw.get("qualityLabel") if isinstance(raw.get("qualityLabel"), str) else ""
    itag = max(_as_int(raw.get("itag")), 0)
    if container == "webm":
        ext = "webm"
    elif container == "mp4":
        ext = "m4a" if kind == "audio" else "mp4"
    else:
        ext = container or ("m4a" if kind == "audio" else "mp4")
    if kind == "audio":
        vcodec = ""
        acodec = codecs[0] if codecs else ""
        codec_rank = _audio_codec_rank(acodec)
        quality = 0
    else:
        vcodec = codecs[0] if codecs else ""
        acodec = codecs[-1] if len(codecs) > 1 else ""
        codec_rank = _video_codec_rank(vcodec, ext)
        quality = _quality_value(quality_label, width, height)
    return {
        "id": str(itag) if itag else f"{ext}-{bitrate}",
        "itag": itag,
        "url": url,
        "mime": mime,
        "ext": ext,
        "container": container,
        "width": width,
        "height": height,
        "fps": fps,
        "bitrate": bitrate,
        "content_length": content_length,
        "quality_label": quality_label,
        "quality": quality,
        "vcodec": vcodec,
        "acodec": acodec,
        "codec_rank": codec_rank,
        "user_agent": user_agent or REQUEST_HEADERS["User-Agent"],
    }


def parse_streaming_data(payload, user_agent=None):
    streaming = _as_dict(_as_dict(payload).get("streamingData"))
    video_formats = []
    audio_formats = []
    progressive_formats = []
    raw_progressive = streaming.get("formats")
    if isinstance(raw_progressive, list):
        for raw in raw_progressive:
            if not isinstance(raw, dict):
                continue
            mime = raw.get("mimeType") if isinstance(raw.get("mimeType"), str) else ""
            if not mime.startswith("video/"):
                continue
            fmt = _parse_format_entry(raw, user_agent, "video")
            if fmt:
                progressive_formats.append(fmt)
    raw_adaptive = streaming.get("adaptiveFormats")
    if isinstance(raw_adaptive, list):
        for raw in raw_adaptive:
            if not isinstance(raw, dict):
                continue
            mime = raw.get("mimeType") if isinstance(raw.get("mimeType"), str) else ""
            if mime.startswith("video/"):
                fmt = _parse_format_entry(raw, user_agent, "video")
                if fmt:
                    video_formats.append(fmt)
            elif mime.startswith("audio/"):
                fmt = _parse_format_entry(raw, user_agent, "audio")
                if fmt:
                    audio_formats.append(fmt)
    video_formats.sort(
        key=lambda f: (f["quality"], f["codec_rank"], f["bitrate"], f["fps"])
    )
    audio_formats.sort(key=lambda f: (f["bitrate"], f["codec_rank"]))
    progressive_formats.sort(key=lambda f: (f["quality"], f["bitrate"]))
    hls = streaming.get("hlsManifestUrl")
    if not (isinstance(hls, str) and _is_allowed_media_url(hls)):
        hls = None
    return {
        "video_formats": video_formats,
        "audio_formats": audio_formats,
        "progressive_formats": progressive_formats,
        "hls": hls,
    }


def playability_message(payload):
    status = _as_dict(_as_dict(payload).get("playabilityStatus"))
    state = status.get("status")
    reason = status.get("reason")
    if state == "OK":
        return None
    detail = str(reason) if reason else str(state or "unknown error")
    if state == "LOGIN_REQUIRED":
        lowered = detail.lower()
        if "bot" in lowered or "sign in" in lowered:
            return (
                f"YouTube requires sign-in: {detail} "
                "(try --cookie, --cookie-file, or --cookies-from-browser)"
            )
        return f"YouTube requires sign-in: {detail}"
    if state == "ERROR":
        return f"video unavailable: {detail}"
    if state == "UNPLAYABLE":
        return f"video unplayable: {detail}"
    return f"YouTube returned {state or 'an error'}: {detail}"


def _mark_short(video):
    formats = video.get("video_formats") or video.get("progressive_formats") or []
    if formats:
        fmt = formats[-1]
        width = _as_int(fmt.get("width"))
        height = _as_int(fmt.get("height"))
        video["is_short"] = bool(width and height and height > width)


def parse_player_response(payload, video_id, user_agent=None):
    payload = _as_dict(payload)
    message = playability_message(payload)
    if message:
        raise YTError(message)
    details = _as_dict(payload.get("videoDetails"))
    returned_id = details.get("videoId")
    if isinstance(returned_id, str) and returned_id and returned_id != video_id:
        raise YTError("YouTube returned an unexpected video")
    video = {
        "id": video_id,
        "title": clean_title(details.get("title") or ""),
        "author": clean_title(details.get("author") or ""),
        "date": "",
        "duration": max(_as_int(details.get("lengthSeconds")), 0),
        "is_live": bool(details.get("isLiveContent")),
        "is_short": False,
        "url": f"https://www.youtube.com/watch?v={video_id}",
    }
    video.update(parse_streaming_data(payload, user_agent=user_agent))
    _mark_short(video)
    return video


def extract_json_object(html, marker):
    if not isinstance(html, str) or not isinstance(marker, str):
        return None
    index = html.find(marker)
    if index < 0:
        return None
    start = html.find("{", index)
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for position in range(start, len(html)):
        char = html[position]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        else:
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(html[start:position + 1])
                    except (ValueError, RecursionError):
                        return None
    return None


def parse_watch_page(html):
    result = {"player": None, "date": "", "title": "", "author": ""}
    if not isinstance(html, str):
        return result
    player = extract_json_object(html, "ytInitialPlayerResponse")
    if isinstance(player, dict):
        result["player"] = player
        details = _as_dict(player.get("videoDetails"))
        if isinstance(details.get("title"), str):
            result["title"] = clean_title(details["title"])
        if isinstance(details.get("author"), str):
            result["author"] = clean_title(details["author"])
    date = ""
    match = re.search(
        r'<meta\s+itemprop="(?:datePublished|uploadDate)"\s+content="([^"]+)"',
        html,
        re.IGNORECASE,
    )
    if not match:
        match = re.search(
            r'<meta\s+content="([^"]+)"\s+itemprop="(?:datePublished|uploadDate)"',
            html,
            re.IGNORECASE,
        )
    if not match:
        match = re.search(r'"publishDate":"([^"]+)"', html)
    if match:
        date = match.group(1).strip()[:10]
    result["date"] = date
    if not result["title"]:
        match = re.search(
            r'<meta\s+name="title"\s+content="([^"]+)"', html, re.IGNORECASE
        )
        if match:
            result["title"] = clean_title(html_lib.unescape(match.group(1)))
    return result


def channel_base_url(channel: str) -> str:
    channel = str(channel or "").strip()
    if not channel:
        raise YTError("channel cannot be empty")
    if channel.startswith(("http://", "https://")):
        try:
            parts = urllib.parse.urlsplit(channel)
            host = (parts.hostname or "").lower()
        except ValueError:
            raise YTError("not a YouTube channel URL") from None
        if not _is_allowed_host(host, ("youtube.com", "youtu.be")):
            raise YTError("not a YouTube channel URL")
        path = parts.path.rstrip("/")
        for tab in ("/videos", "/shorts", "/streams", "/featured", "/playlists"):
            if path.lower().endswith(tab):
                path = path[: -len(tab)]
                break
        if not path:
            raise YTError("not a YouTube channel URL")
        return f"https://www.youtube.com{path}"
    if channel.startswith("@"):
        return f"https://www.youtube.com/{channel.rstrip('/')}"
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel):
        return f"https://www.youtube.com/channel/{channel}"
    return f"https://www.youtube.com/@{channel}"


def _video_id_from_lockup(view):
    if not isinstance(view, dict):
        return None
    content_id = view.get("contentId")
    if _is_valid_video_id(content_id):
        return content_id
    return None


def _video_id_from_shorts_view(view):
    if not isinstance(view, dict):
        return None
    entity = view.get("entityId")
    if isinstance(entity, str):
        candidate = entity.rsplit("-", 1)[-1]
        if _is_valid_video_id(candidate):
            return candidate
    command = _as_dict(_as_dict(view.get("onTap")).get("innertubeCommand"))
    reel = _as_dict(command.get("reelWatchEndpoint"))
    if _is_valid_video_id(reel.get("videoId")):
        return reel["videoId"]
    web = _as_dict(_as_dict(command.get("commandMetadata")).get("webCommandMetadata"))
    url = web.get("url")
    if isinstance(url, str):
        match = re.search(r"/shorts/([A-Za-z0-9_-]{11})", url)
        if match:
            return match.group(1)
    return None


def extract_channel_video_ids(data, kind="video"):
    ids = []
    seen = set()

    def add(candidate):
        if _is_valid_video_id(candidate) and candidate not in seen:
            seen.add(candidate)
            ids.append(candidate)

    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            matched = False
            if kind == "short":
                if isinstance(node.get("shortsLockupViewModel"), dict):
                    add(_video_id_from_shorts_view(node["shortsLockupViewModel"]))
                    matched = True
                elif isinstance(node.get("reelItemRenderer"), dict):
                    add(node["reelItemRenderer"].get("videoId"))
                    matched = True
                elif isinstance(node.get("entityId"), str) and node["entityId"].startswith(
                    "shorts-shelf-item-"
                ):
                    add(node["entityId"].rsplit("-", 1)[-1])
                    matched = True
            else:
                if isinstance(node.get("videoRenderer"), dict):
                    add(node["videoRenderer"].get("videoId"))
                    matched = True
                elif isinstance(node.get("gridVideoRenderer"), dict):
                    add(node["gridVideoRenderer"].get("videoId"))
                    matched = True
                elif isinstance(node.get("compactVideoRenderer"), dict):
                    add(node["compactVideoRenderer"].get("videoId"))
                    matched = True
                elif isinstance(node.get("reelItemRenderer"), dict):
                    add(node["reelItemRenderer"].get("videoId"))
                    matched = True
                elif isinstance(node.get("lockupViewModel"), dict):
                    add(_video_id_from_lockup(node["lockupViewModel"]))
                    matched = True
                elif _is_valid_video_id(node.get("contentId")) and "contentType" in node:
                    add(node.get("contentId"))
                    matched = True
            if matched:
                continue
            stack.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            stack.extend(reversed(node))
    return ids


class YouTubeClient:
    def __init__(self, proxy=None, cookie=None, max_retries=3):
        self.cookies = http.cookiejar.CookieJar()
        handlers = [_RedirectGuard(YOUTUBE_ALLOWED_DOMAINS, strip_sensitive=True)]
        if proxy:
            handlers.append(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            )
        self.opener = urllib.request.build_opener(*handlers)
        self.cookie = cookie.strip() if cookie else None
        if self.cookie and re.search(r"[\x00-\x1f\x7f]", self.cookie):
            raise YTError("cookie contains invalid control characters")
        self.authenticated = bool(self.cookie)
        self.max_retries = max(int(max_retries), 0)
        self._visitor_data = None

    def _open(self, url, data=None, headers=None):
        merged = dict(REQUEST_HEADERS)
        if self.cookie:
            merged["Cookie"] = self.cookie
        if headers:
            merged.update(headers)
        method = "POST" if data is not None else "GET"
        for attempt in range(self.max_retries + 1):
            request = urllib.request.Request(
                url, data=data, headers=merged, method=method
            )
            try:
                return self.opener.open(request, timeout=30)
            except urllib.error.HTTPError as exc:
                try:
                    exc.read()
                except Exception:
                    pass
                if (exc.code == 429 or 500 <= exc.code < 600) and attempt < self.max_retries:
                    delay = rate_limit_delay(exc.headers, attempt)
                    if delay <= MAX_RATE_LIMIT_WAIT:
                        time.sleep(delay)
                        continue
                if exc.code == 404:
                    message = "video not found (deleted or removed)"
                elif exc.code == 429:
                    message = rate_limit_message(exc.headers)
                elif exc.code in (401, 403):
                    message = "YouTube refused the request (auth or rate limit)"
                else:
                    message = f"YouTube API returned HTTP {exc.code}"
                raise YTError(message, status=exc.code) from None
            except urllib.error.URLError as exc:
                raise YTError(f"network error: {exc.reason}") from None
        raise YTError("YouTube refused the request (auth or rate limit)")

    def _read_json(self, response):
        raw = response.read()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise YTError("invalid response from YouTube") from None
        if not isinstance(payload, dict):
            raise YTError("unexpected response from YouTube")
        return payload

    def _player_url(self) -> str:
        return f"{INNERTUBE_PLAYER_URL}?prettyPrint=false"

    def player(self, video_id: str, client_name: str) -> dict:
        spec = INNERTUBE_CLIENTS[client_name]
        body = {
            "context": {"client": dict(spec["context"])},
            "videoId": video_id,
            "contentCheckOk": True,
            "racyCheckOk": True,
            "playbackContext": {
                "contentPlaybackContext": {
                    "html5Preference": "HTML5_PREF_WANTS",
                }
            },
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": spec["user_agent"],
            "X-YouTube-Client-Name": str(spec["client_id"]),
            "X-YouTube-Client-Version": spec["client_version"],
            "Accept-Language": "en-US,en;q=0.9",
        }
        if self._visitor_data:
            headers["X-Goog-Visitor-Id"] = self._visitor_data
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        response = self._open(self._player_url(), data=data, headers=headers)
        payload = self._read_json(response)
        visitor = _as_dict(payload.get("responseContext")).get("visitorData")
        if isinstance(visitor, str) and visitor:
            self._visitor_data = visitor
        return payload

    def _fetch_html(self, url: str) -> str:
        response = self._open(url)
        raw = response.read()
        return raw.decode("utf-8", "replace")

    def fetch_watch(self, video_id: str) -> dict:
        try:
            html = self._fetch_html(f"https://www.youtube.com/watch?v={video_id}")
        except YTError:
            return {"player": None, "date": "", "title": "", "author": ""}
        return parse_watch_page(html)

    def fetch_video(self, video_id: str) -> dict:
        watch = self.fetch_watch(video_id)
        watch_player = watch.get("player")
        errors = []
        chosen = None
        for client_name in PRIMARY_CLIENTS:
            try:
                payload = self.player(video_id, client_name)
            except YTError as exc:
                errors.append(str(exc))
                continue
            status = _as_dict(payload.get("playabilityStatus")).get("status")
            if status != "OK":
                message = playability_message(payload)
                if message:
                    errors.append(message)
                continue
            try:
                video = parse_player_response(
                    payload,
                    video_id,
                    user_agent=INNERTUBE_CLIENTS[client_name]["user_agent"],
                )
            except YTError as exc:
                errors.append(str(exc))
                continue
            if (
                video["video_formats"]
                or video["progressive_formats"]
                or video["hls"]
            ):
                chosen = video
                break
            errors.append("no playable formats returned")
        if chosen is None and isinstance(watch_player, dict):
            try:
                fallback = parse_player_response(
                    watch_player, video_id, user_agent=REQUEST_HEADERS["User-Agent"]
                )
            except YTError as exc:
                errors.append(str(exc))
                fallback = None
            if fallback and (fallback["progressive_formats"] or fallback["hls"]):
                chosen = fallback
        if chosen is None:
            raise YTError(errors[-1] if errors else "could not extract video")
        if not chosen.get("date"):
            chosen["date"] = watch.get("date") or ""
        if not chosen.get("title"):
            chosen["title"] = watch.get("title") or ""
        if not chosen.get("author"):
            chosen["author"] = watch.get("author") or ""
        if isinstance(watch_player, dict):
            try:
                watch_formats = parse_streaming_data(
                    watch_player, user_agent=REQUEST_HEADERS["User-Agent"]
                )
            except Exception:
                watch_formats = {}
            existing = {
                (fmt["itag"], fmt["ext"])
                for fmt in chosen.get("progressive_formats", [])
            }
            for fmt in watch_formats.get("progressive_formats", []):
                key = (fmt["itag"], fmt["ext"])
                if key not in existing:
                    chosen["progressive_formats"].append(fmt)
                    existing.add(key)
            chosen["progressive_formats"].sort(
                key=lambda f: (f["quality"], f["bitrate"])
            )
        _mark_short(chosen)
        return chosen

    def fetch_progressive(self, video_id: str) -> list[dict]:
        for client_name in PROGRESSIVE_CLIENTS:
            try:
                payload = self.player(video_id, client_name)
            except YTError:
                continue
            if _as_dict(payload.get("playabilityStatus")).get("status") != "OK":
                continue
            parsed = parse_streaming_data(
                payload, user_agent=INNERTUBE_CLIENTS[client_name]["user_agent"]
            )
            if parsed["progressive_formats"]:
                return parsed["progressive_formats"]
        return []

    def _fetch_channel_tab(self, base: str, tab: str):
        try:
            html = self._fetch_html(f"{base}/{tab}")
        except YTError as exc:
            if exc.status == 404:
                return None
            raise
        data = extract_json_object(html, "ytInitialData")
        if not isinstance(data, dict):
            return None
        return data

    def fetch_channel_videos(self, channel: str, limit: int = 20) -> list[str]:
        base = channel_base_url(channel)
        limit = max(int(limit), 1)
        videos_data = self._fetch_channel_tab(base, "videos")
        shorts_data = self._fetch_channel_tab(base, "shorts")
        videos = extract_channel_video_ids(videos_data, kind="video")
        shorts = extract_channel_video_ids(shorts_data, kind="short")
        combined = []
        seen = set()
        index = 0
        while len(combined) < limit and (
            index < len(videos) or index < len(shorts)
        ):
            for pool in (videos, shorts):
                if index < len(pool):
                    video_id = pool[index]
                    if video_id not in seen:
                        seen.add(video_id)
                        combined.append(video_id)
                        if len(combined) >= limit:
                            break
            index += 1
        if not combined:
            raise YTError(f"no videos found for channel {channel}")
        return combined


def pick_format(formats: list[dict], max_height=None):
    if not formats:
        return None
    if max_height:
        capped = [
            fmt for fmt in formats
            if fmt.get("quality") and fmt["quality"] <= max_height
        ]
        if capped:
            return capped[-1]
    return formats[-1]


def pick_audio_format(formats: list[dict], target_ext: str = "mp4"):
    if not formats:
        return None
    preferred = None
    if target_ext in ("mp4", "mov"):
        preferred = [fmt for fmt in formats if fmt.get("ext") == "m4a"]
    elif target_ext == "webm":
        preferred = [fmt for fmt in formats if fmt.get("ext") == "webm"]
    pool = preferred or formats
    return pool[-1]


def parse_quality(value: str) -> int:
    match = re.fullmatch(r"(\d{3,4})p?", str(value).strip().lower())
    if not match:
        raise argparse.ArgumentTypeError("quality must be a height like 720 or 1080p")
    return int(match.group(1))


def parse_jobs(value: str) -> int:
    try:
        jobs = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("jobs must be a positive integer")
    if jobs < 1:
        raise argparse.ArgumentTypeError("jobs must be at least 1")
    return jobs


def parse_limit(value: str) -> int:
    try:
        count = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer")
    if count < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return count


def parse_size(value: str) -> int:
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(b|kb|mb|gb)?\s*", str(value).lower())
    if not match:
        raise argparse.ArgumentTypeError("size must be like 500KB or 10MB")
    number = float(match.group(1))
    unit = match.group(2) or "b"
    multiplier = {"b": 1, "kb": 1024, "mb": 1024 ** 2, "gb": 1024 ** 3}[unit]
    try:
        return int(number * multiplier)
    except OverflowError:
        raise argparse.ArgumentTypeError("size is too large") from None


def parse_format(value: str) -> str:
    fmt = str(value).strip().lower().lstrip(".")
    if fmt not in ALL_FORMATS:
        allowed = ", ".join(ALL_FORMATS)
        raise argparse.ArgumentTypeError(f"format must be one of: {allowed}")
    return fmt


def resolve_formats(args):
    fmt = getattr(args, "format", None)
    audio_only = bool(getattr(args, "audio_only", False)) or fmt == "mp3"
    video_format = fmt if fmt in VIDEO_FORMATS else None
    return audio_only, video_format


def validate_template(template: str) -> str:
    def reject():
        allowed = ", ".join("{" + field + "}" for field in TEMPLATE_FIELDS)
        raise argparse.ArgumentTypeError(
            f"invalid template — allowed placeholders: {allowed}"
        ) from None

    try:
        for _literal, field_name, format_spec, _conversion in string.Formatter().parse(
            template
        ):
            if field_name is None:
                continue
            if field_name not in TEMPLATE_FIELDS:
                reject()
            if "{" in format_spec or "}" in format_spec:
                reject()
    except (KeyError, ValueError, IndexError, AttributeError, TypeError):
        reject()
    try:
        template.format_map({field: "x" for field in TEMPLATE_FIELDS})
    except (KeyError, ValueError, IndexError, AttributeError, TypeError):
        reject()
    return template


def render_template(
    template: str,
    username: str,
    media_id: str,
    title: str,
    date: str,
    width=0,
    height=0,
    ext: str = "",
    media_type: str = "",
) -> Path:
    values = {
        "username": username or "",
        "id": str(media_id),
        "title": title or "",
        "date": date or "",
        "width": str(width) if width else "",
        "height": str(height) if height else "",
        "ext": ext or "",
        "type": media_type or "",
    }
    try:
        rendered = template.format_map(values)
    except (KeyError, ValueError, IndexError, AttributeError, TypeError):
        rendered = DEFAULT_TEMPLATE.format_map(values)
    rendered = re.sub(r"\[\s*\]", "", rendered)
    rendered = re.sub(r"\s+", " ", rendered).strip()
    parts = []
    for part in re.split(r"[\\/]+", rendered):
        part = re.sub(r'[<>:"|?*\x00-\x1f]', " ", part)
        part = re.sub(r"\s+", " ", part).strip(" .")
        if part:
            parts.append(part)
    if not parts:
        fallback = f"{values['username']} - {values['id']}".strip(" -")
        parts = [re.sub(r'[<>:"|?*\x00-\x1f]', " ", fallback or values["id"])]
    return Path(*parts)


def video_format_summary(video: dict) -> dict:
    return {
        "video_id": video["id"],
        "title": video.get("title", ""),
        "author": video.get("author", ""),
        "date": video.get("date", ""),
        "duration": video.get("duration", 0),
        "is_short": bool(video.get("is_short")),
        "hls": bool(video.get("hls")),
        "formats": [
            {
                "id": fmt["id"],
                "itag": fmt["itag"],
                "ext": fmt["ext"],
                "width": fmt["width"],
                "height": fmt["height"],
                "fps": fmt["fps"],
                "vcodec": fmt.get("vcodec", ""),
                "quality": fmt.get("quality", 0),
                "bitrate": fmt["bitrate"],
                "size": fmt.get("content_length", 0),
            }
            for fmt in video.get("video_formats", [])
        ],
        "audio_formats": [
            {
                "id": fmt["id"],
                "itag": fmt["itag"],
                "ext": fmt["ext"],
                "acodec": fmt.get("acodec", ""),
                "bitrate": fmt["bitrate"],
                "size": fmt.get("content_length", 0),
            }
            for fmt in video.get("audio_formats", [])
        ],
        "progressive_formats": [
            {
                "id": fmt["id"],
                "itag": fmt["itag"],
                "ext": fmt["ext"],
                "width": fmt["width"],
                "height": fmt["height"],
                "fps": fmt["fps"],
                "vcodec": fmt.get("vcodec", ""),
                "acodec": fmt.get("acodec", ""),
                "quality": fmt.get("quality", 0),
                "bitrate": fmt["bitrate"],
                "size": fmt.get("content_length", 0),
            }
            for fmt in video.get("progressive_formats", [])
        ],
    }


def build_client(args) -> YouTubeClient:
    cookie = getattr(args, "cookie", None)
    if not cookie:
        cookie_file = getattr(args, "cookie_file", None)
        if cookie_file:
            cookie = load_cookie_file(cookie_file)
    if not cookie:
        browser = getattr(args, "cookies_from_browser", None)
        if browser:
            cookie = cookies_from_browser(browser)
    return YouTubeClient(
        proxy=getattr(args, "proxy", None),
        cookie=cookie,
        max_retries=getattr(args, "retries", 3),
    )


def print_progress(state: dict, label: str, downloaded: int, total: int) -> None:
    elapsed = max(time.time() - state["start"], 0.001)
    speed = downloaded / elapsed
    if total:
        line = f"  {label}: {downloaded / total * 100:5.1f}%"
    else:
        line = f"  {label}: {format_bytes(downloaded)}"
    line += f"  {format_bytes(speed)}/s"
    if total:
        eta = (total - downloaded) / max(speed, 1)
        line += f"  ETA {int(eta)}s"
    print("\r" + line.ljust(96), end="", flush=True)


def download_to(
    url: str,
    dest: Path,
    label: str,
    proxy=None,
    show_progress: bool = True,
    quiet: bool = False,
    min_size=None,
    user_agent=None,
):
    _require_media_url(url)
    part = dest.with_name(dest.name + ".part")
    base_headers = {"User-Agent": user_agent or REQUEST_HEADERS["User-Agent"]}
    handlers = [_RedirectGuard(MEDIA_ALLOWED_DOMAINS)]
    if proxy:
        handlers.append(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    opener = urllib.request.build_opener(*handlers)
    last_error = None
    for attempt in range(1, 4):
        try:
            existing = part.stat().st_size if part.exists() else 0
            headers = dict(base_headers)
            if existing > 0:
                headers["Range"] = f"bytes={existing}-"
            request = urllib.request.Request(url, headers=headers)
            with opener.open(request, timeout=30) as response:
                status = getattr(response, "status", None) or response.getcode()
                try:
                    content_length = max(
                        int(response.headers.get("Content-Length") or 0), 0
                    )
                except (TypeError, ValueError):
                    content_length = 0
                if existing > 0 and status == 206:
                    content_range = (
                        response.headers.get("Content-Range") or ""
                    ).strip()
                    match = re.fullmatch(
                        r"bytes\s+(\d+)-(\d+)/(\d+|\*)", content_range
                    )
                    if match:
                        if int(match.group(1)) != existing:
                            part.unlink(missing_ok=True)
                            raise OSError(
                                "server resumed download at the wrong offset"
                            )
                        if match.group(3) != "*":
                            total = int(match.group(3))
                        else:
                            total = existing + content_length
                    else:
                        total = existing + content_length
                    if total and existing > total:
                        part.unlink(missing_ok=True)
                        raise OSError(
                            "resume offset is past the end of the remote file"
                        )
                    mode = "ab"
                    downloaded = existing
                else:
                    total = content_length
                    mode = "wb"
                    downloaded = 0
                if min_size is not None and total and total < min_size:
                    if part.exists():
                        part.unlink()
                    return "filtered"
                state = {"start": time.time(), "last_print": 0.0}
                with open(part, mode) as out:
                    while True:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        downloaded += len(chunk)
                        now = time.time()
                        if show_progress and now - state["last_print"] >= 0.15:
                            state["last_print"] = now
                            print_progress(state, label, downloaded, total)
                    if show_progress:
                        print_progress(state, label, downloaded, total)
            if total and downloaded < total:
                raise OSError(f"incomplete download ({downloaded}/{total} bytes)")
            if min_size is not None and part.stat().st_size < min_size:
                part.unlink()
                if show_progress:
                    print("\r" + " " * 96 + "\r", end="")
                return "filtered"
            os.replace(part, dest)
            if show_progress:
                print("\r" + " " * 96 + "\r", end="")
            return None
        except KeyboardInterrupt:
            if show_progress:
                print("\r" + " " * 96 + "\r", end="")
            raise
        except Exception as exc:
            last_error = exc
            if show_progress:
                print("\r" + " " * 96 + "\r", end="")
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 416 and part.exists():
                part.unlink()
            if attempt < 3:
                if not quiet:
                    print(f"  retrying ({attempt}/3) after: {exc}")
                time.sleep(1)
    raise YTError(f"download failed: {last_error}")


def _ffmpeg_path() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise YTError(
            "ffmpeg not found in PATH "
            "(needed for combining video and audio, conversion, --audio-only or HLS)"
        )
    return ffmpeg


def _run_ffmpeg(command: list[str], env=None) -> None:
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0:
        raise YTError(f"ffmpeg failed: {result.stderr.strip()[:200]}")


def convert_to_mp3(src: Path, mp3_path: Path) -> None:
    _run_ffmpeg(
        [
            _ffmpeg_path(),
            "-nostdin",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-vn",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(mp3_path),
        ]
    )


def convert_video(src: Path, dest: Path, target: str) -> None:
    ffmpeg = _ffmpeg_path()
    base = [ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-i", str(src)]
    attempts = [["-c", "copy"]]
    codec_args = VIDEO_CODEC_ARGS.get(target)
    if codec_args and codec_args != attempts[0]:
        attempts.append(codec_args)
    last_error = ""
    for codec in attempts:
        result = subprocess.run(
            base + codec + [str(dest)],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return
        last_error = result.stderr.strip()[:200]
    raise YTError(f"ffmpeg conversion failed: {last_error}")


def mux_media(video_src: Path, audio_src: Path, dest: Path, target: str) -> None:
    ffmpeg = _ffmpeg_path()
    base = [
        ffmpeg,
        "-nostdin",
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(video_src),
        "-i",
        str(audio_src),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-shortest",
    ]
    attempts = [["-c", "copy"]]
    codec_args = VIDEO_CODEC_ARGS.get(target)
    if codec_args and codec_args != attempts[0]:
        attempts.append(codec_args)
    last_error = ""
    for codec in attempts:
        result = subprocess.run(
            base + codec + [str(dest)],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return
        last_error = result.stderr.strip()[:200]
    raise YTError(f"ffmpeg mux failed: {last_error}")


def convert_media(src: Path, dest: Path, target: str) -> None:
    target = target.lower()
    if target == "mp3":
        convert_to_mp3(src, dest)
    elif target in VIDEO_FORMATS:
        convert_video(src, dest, target)
    else:
        raise YTError(f"unsupported format: {target}")


def download_hls(
    url: str,
    dest: Path,
    label: str,
    proxy=None,
    show_progress: bool = True,
    quiet: bool = False,
    min_size=None,
):
    _require_media_url(url)
    ffmpeg = _ffmpeg_path()
    if show_progress and not quiet:
        print(f"  {label}: downloading HLS stream...")
    env = dict(os.environ)
    if proxy:
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            env[key] = proxy
    tmp = dest.with_name(dest.stem + ".hls" + dest.suffix)
    if tmp.exists():
        tmp.unlink()
    try:
        _run_ffmpeg(
            [
                ffmpeg,
                "-nostdin",
                "-y",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "http,https,tls,tcp,crypto",
                "-i",
                url,
                "-c",
                "copy",
                str(tmp),
            ],
            env=env,
        )
        if min_size is not None and tmp.exists() and tmp.stat().st_size < min_size:
            return "filtered"
        os.replace(tmp, dest)
        return None
    finally:
        if tmp.exists():
            tmp.unlink()


def _print_format_rows(rows):
    print(f"    {'itag':<6}{'ext':<6}{'res':<12}{'fps':<5}{'codec':<12}{'bitrate':<12}size")
    for fmt in rows:
        res = f"{fmt['width']}x{fmt['height']}" if fmt.get("width") else "-"
        fps = str(fmt["fps"]) if fmt.get("fps") else "-"
        codec = fmt.get("vcodec") or fmt.get("acodec") or "-"
        bitrate = f"{fmt['bitrate'] // 1000} kbps" if fmt.get("bitrate") else "-"
        size = format_bytes(fmt["content_length"]) if fmt.get("content_length") else "-"
        print(
            f"    {str(fmt['id']):<6}{fmt['ext']:<6}{res:<12}{fps:<5}"
            f"{codec:<12}{bitrate:<12}{size}"
        )


def list_formats(urls: list[str], args=None) -> int:
    client = build_client(args) if args is not None else YouTubeClient()
    json_mode = bool(getattr(args, "json", False)) if args is not None else False
    results = []
    rc = 0
    for url in urls:
        entry = {"url": url, "ok": False, "error": None}
        if not json_mode:
            print(f"\n{url}")
        try:
            video_id = extract_video_id(url)
            video = client.fetch_video(video_id)
        except YTError as exc:
            rc = 1
            entry["error"] = str(exc)
            results.append(entry)
            if not json_mode:
                print(f"  failed: {exc}")
            continue
        entry.update(ok=True, **video_format_summary(video))
        results.append(entry)
        if json_mode:
            continue
        kind = "short" if video.get("is_short") else "video"
        print(f"  {kind}: {video.get('title') or video['id']}")
        if video.get("author"):
            print(f"  channel: {video['author']}")
        meta = []
        if video.get("duration"):
            meta.append(f"duration {format_duration(video['duration'])}")
        if video.get("date"):
            meta.append(f"date {video['date']}")
        if meta:
            print("  " + " · ".join(meta))
        if video.get("video_formats"):
            print("  adaptive video:")
            _print_format_rows(video["video_formats"])
        if video.get("audio_formats"):
            print("  adaptive audio:")
            _print_format_rows(video["audio_formats"])
        if video.get("progressive_formats"):
            print("  muxed (video+audio):")
            _print_format_rows(video["progressive_formats"])
        if video.get("hls"):
            print("  hls: available")
    if json_mode:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    return rc


def read_input_files(paths) -> list[str]:
    chunks = []
    for path in paths:
        try:
            chunks.append(
                Path(path).expanduser().read_text(encoding="utf-8", errors="replace")
            )
        except OSError as exc:
            raise YTError(f"could not read input file {path}: {exc}") from None
    return chunks


def write_manifest(path, entries) -> None:
    if not entries:
        return
    manifest_path = Path(path).expanduser()
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_path, "a", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _safe_filename_part(value) -> str:
    text = re.sub(r'[<>:"|?*\x00-\x1f\\/]', " ", str(value))
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text


def _unique_destination(outdir, base, target_ext, media_id, claimed):
    dest = outdir / base.parent / f"{base.name}.{target_ext}"
    safe_id = _safe_filename_part(media_id) or "media"
    counter = 2
    while dest in claimed:
        suffix = f" [{safe_id}]" if counter == 2 else f" [{safe_id}-{counter}]"
        dest = outdir / base.parent / f"{base.name}{suffix}.{target_ext}"
        counter += 1
    claimed.add(dest)
    return dest


def _check_min_size(dest: Path, min_size) -> str:
    if min_size is not None and dest.exists() and dest.stat().st_size < min_size:
        dest.unlink()
        return "filtered"
    return None


def run_batch(urls: list[str], args, channels=None) -> int:
    outdir = args.output.expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    client = build_client(args)
    json_mode = bool(getattr(args, "json", False))
    skip_existing = bool(getattr(args, "skip_existing", False))
    proxy = getattr(args, "proxy", None)
    quality = getattr(args, "quality", None)
    template = getattr(args, "template", DEFAULT_TEMPLATE)
    jobs = getattr(args, "jobs", 1)
    dry_run = bool(getattr(args, "dry_run", False))
    min_size = getattr(args, "min_size", None)
    manifest_path = getattr(args, "manifest", None)
    limit = getattr(args, "limit", 20)
    audio_only, video_format = resolve_formats(args)
    channels = channels or []
    has_ffmpeg = bool(shutil.which("ffmpeg"))

    downloaded_files = []
    skipped_files = []
    filtered_files = []
    planned_files = []
    failed_urls = []
    errors = []
    tasks = []
    manifest_entries = []
    duplicates = 0
    seen_videos = set()
    claimed_dests = set()

    def manifest_record(url, status, **extra):
        if not manifest_path or dry_run:
            return
        entry = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "url": url,
            "status": status,
        }
        entry.update(extra)
        manifest_entries.append(entry)

    def fail(url, message):
        if url not in failed_urls:
            failed_urls.append(url)
        errors.append({"url": url, "error": message})
        manifest_record(url, "failed", error=message)
        if not json_mode:
            print(f"  failed: {message}")

    sources = [("url", url) for url in urls] + [("channel", ch) for ch in channels]
    for index, (source_kind, source) in enumerate(sources, 1):
        label = source if source_kind == "url" else f"@{source.lstrip('@')}"
        if not json_mode:
            print(f"[{index}/{len(sources)}] {label}")
        if source_kind == "channel":
            try:
                video_ids = client.fetch_channel_videos(source, limit)
            except YTError as exc:
                fail(label, str(exc))
                continue
            entries = [
                (f"https://www.youtube.com/watch?v={video_id}", video_id)
                for video_id in video_ids
            ]
        else:
            try:
                video_id = extract_video_id(source)
            except YTError as exc:
                fail(label, str(exc))
                continue
            entries = [(label, video_id)]

        for entry_label, video_id in entries:
            if video_id in seen_videos:
                duplicates += 1
                continue
            seen_videos.add(video_id)
            try:
                video = client.fetch_video(video_id)
            except YTError as exc:
                fail(entry_label if source_kind == "channel" else label, str(exc))
                continue
            if not has_ffmpeg and not video.get("progressive_formats"):
                try:
                    video["progressive_formats"] = client.fetch_progressive(video_id)
                except YTError:
                    pass
            username = video.get("author") or "youtube"
            title = video.get("title") or ""
            date = video.get("date") or ""
            media_type = "short" if video.get("is_short") else "video"
            attempt_label = entry_label if source_kind == "channel" else label
            video_url = f"https://www.youtube.com/watch?v={video_id}"

            if audio_only:
                if not has_ffmpeg:
                    fail(attempt_label, "ffmpeg not found in PATH (needed for --audio-only)")
                    continue
                audio_format = (
                    video["audio_formats"][-1] if video.get("audio_formats") else None
                )
                progressive_format = None
                if audio_format is None:
                    progressive_format = pick_format(
                        video.get("progressive_formats", []), quality
                    )
                    if progressive_format is None:
                        fail(attempt_label, "no audio stream found")
                        continue
                display = (
                    pick_format(video.get("video_formats", []), quality)
                    or progressive_format
                    or audio_format
                    or {}
                )
                width = display.get("width", 0)
                height = display.get("height", 0)
                target_ext = "mp3"
                source_format = audio_format or progressive_format
                base = render_template(
                    template,
                    username,
                    video_id,
                    title,
                    date,
                    width=width,
                    height=height,
                    ext=target_ext,
                    media_type=media_type,
                )
                dest = _unique_destination(
                    outdir, base, target_ext, video_id, claimed_dests
                )
                tasks.append(
                    {
                        "url": attempt_label,
                        "video_id": video_id,
                        "video": video,
                        "mode": "audio",
                        "source_format": source_format,
                        "audio_format": None,
                        "dest": dest,
                        "label": dest.stem,
                        "target_ext": target_ext,
                    }
                )
                continue

            target_ext = video_format or "mp4"
            source_format = None
            audio_format = None
            mode = None
            if has_ffmpeg and video.get("video_formats"):
                source_format = pick_format(video["video_formats"], quality)
                audio_format = pick_audio_format(
                    video.get("audio_formats", []), target_ext=target_ext
                )
                if audio_format:
                    mode = "mux"
                elif video.get("progressive_formats"):
                    source_format = pick_format(
                        video["progressive_formats"], quality
                    )
                    mode = "progressive"
                else:
                    mode = "video_only"
            else:
                progressive_format = pick_format(
                    video.get("progressive_formats", []), quality
                )
                if progressive_format:
                    source_format = progressive_format
                    mode = "progressive"
                elif not has_ffmpeg and (
                    video.get("video_formats") or video.get("audio_formats")
                ):
                    fail(
                        attempt_label,
                        "ffmpeg not found in PATH "
                        "(needed to combine video and audio streams)",
                    )
                    continue
                elif video.get("hls"):
                    if not has_ffmpeg:
                        fail(
                            attempt_label,
                            "ffmpeg not found in PATH (needed for HLS streams)",
                        )
                        continue
                    mode = "hls"
                else:
                    fail(attempt_label, "no downloadable video stream found")
                    continue

            if (
                mode in ("progressive", "video_only")
                and source_format
                and target_ext != source_format.get("ext")
                and not has_ffmpeg
            ):
                fail(
                    attempt_label,
                    "ffmpeg not found in PATH (needed for format conversion)",
                )
                continue

            display = (
                source_format
                or (video.get("video_formats") or [{}])[-1]
                or {}
            )
            width = display.get("width", 0)
            height = display.get("height", 0)
            base = render_template(
                template,
                username,
                video_id,
                title,
                date,
                width=width,
                height=height,
                ext=target_ext,
                media_type=media_type,
            )
            dest = _unique_destination(
                outdir, base, target_ext, video_id, claimed_dests
            )
            tasks.append(
                {
                    "url": attempt_label,
                    "video_id": video_id,
                    "video": video,
                    "mode": mode,
                    "source_format": source_format,
                    "audio_format": audio_format,
                    "dest": dest,
                    "label": dest.stem,
                    "target_ext": target_ext,
                }
            )

    if dry_run:
        if not json_mode:
            print()
        for task in tasks:
            dest = task["dest"]
            if skip_existing and dest.exists() and dest.stat().st_size > 0:
                skipped_files.append(str(dest))
                if not json_mode:
                    print(f"  skipped (exists): {dest}")
            else:
                planned_files.append(str(dest))
                if not json_mode:
                    print(f"  would save: {dest}")
        if json_mode:
            summary = {
                "dry_run": True,
                "downloaded": 0,
                "skipped": len(skipped_files),
                "filtered": 0,
                "failed": len(failed_urls),
                "duplicates_skipped": duplicates,
                "files": [],
                "skipped_files": skipped_files,
                "filtered_files": [],
                "planned": len(planned_files),
                "planned_files": planned_files,
                "failed_urls": failed_urls,
                "errors": errors,
            }
            print(json.dumps(summary, indent=2, ensure_ascii=False))
        else:
            print()
            parts = [f"{len(planned_files)} planned"]
            if skipped_files:
                parts.append(f"{len(skipped_files)} skipped")
            parts.append(f"{len(failed_urls)} failed")
            print(f"Done: {', '.join(parts)}.")
            if failed_urls:
                print("Failed URLs:")
                for url in failed_urls:
                    print(f"  {url}")
        return 1 if failed_urls else 0

    parallel = jobs > 1 and len(tasks) > 1
    show_progress = not json_mode and not parallel

    def download_call(url, path, label, user_agent=None):
        return download_to(
            url,
            path,
            label,
            proxy=proxy,
            show_progress=show_progress,
            quiet=json_mode,
            user_agent=user_agent,
        )

    def process(task):
        dest = task["dest"]
        if skip_existing and dest.exists() and dest.stat().st_size > 0:
            return "skipped"
        dest.parent.mkdir(parents=True, exist_ok=True)
        mode = task["mode"]
        label = task["label"]
        target_ext = task["target_ext"]
        if mode == "hls":
            url = task["video"]["hls"]
            if target_ext == "mp4":
                status = download_hls(
                    url,
                    dest,
                    label,
                    proxy=proxy,
                    show_progress=show_progress,
                    quiet=json_mode,
                )
                if status == "filtered":
                    return "filtered"
            else:
                with tempfile.TemporaryDirectory(dir=outdir) as tmpdir:
                    tmp = Path(tmpdir) / "source.mp4"
                    status = download_hls(
                        url,
                        tmp,
                        label,
                        proxy=proxy,
                        show_progress=show_progress,
                        quiet=json_mode,
                    )
                    if status == "filtered":
                        return "filtered"
                    conv = dest.with_name(dest.stem + ".converting" + dest.suffix)
                    try:
                        convert_media(tmp, conv, target_ext)
                        os.replace(conv, dest)
                    finally:
                        if conv.exists():
                            conv.unlink()
            return _check_min_size(dest, min_size) or "downloaded"

        if mode == "audio":
            source = task["source_format"]
            with tempfile.TemporaryDirectory(dir=outdir) as tmpdir:
                src_ext = source.get("ext") or "m4a"
                src = Path(tmpdir) / f"source.{src_ext}"
                status = download_call(
                    source["url"], src, label, user_agent=source.get("user_agent")
                )
                if status == "filtered":
                    return "filtered"
                conv = dest.with_name(dest.stem + ".converting" + dest.suffix)
                try:
                    convert_media(src, conv, "mp3")
                    os.replace(conv, dest)
                finally:
                    if conv.exists():
                        conv.unlink()
            return _check_min_size(dest, min_size) or "downloaded"

        if mode == "progressive":
            source = task["source_format"]
            url = source["url"]
            user_agent = source.get("user_agent")
            if target_ext == source.get("ext"):
                status = download_call(url, dest, label, user_agent=user_agent)
                if status == "filtered":
                    return "filtered"
            else:
                with tempfile.TemporaryDirectory(dir=outdir) as tmpdir:
                    src_ext = source.get("ext") or "mp4"
                    src = Path(tmpdir) / f"source.{src_ext}"
                    status = download_call(url, src, label, user_agent=user_agent)
                    if status == "filtered":
                        return "filtered"
                    conv = dest.with_name(dest.stem + ".converting" + dest.suffix)
                    try:
                        convert_media(src, conv, target_ext)
                        os.replace(conv, dest)
                    finally:
                        if conv.exists():
                            conv.unlink()
            return _check_min_size(dest, min_size) or "downloaded"

        if mode == "video_only":
            source = task["source_format"]
            url = source["url"]
            user_agent = source.get("user_agent")
            if target_ext == source.get("ext"):
                status = download_call(url, dest, label, user_agent=user_agent)
                if status == "filtered":
                    return "filtered"
            else:
                with tempfile.TemporaryDirectory(dir=outdir) as tmpdir:
                    src_ext = source.get("ext") or "mp4"
                    src = Path(tmpdir) / f"source.{src_ext}"
                    status = download_call(url, src, label, user_agent=user_agent)
                    if status == "filtered":
                        return "filtered"
                    conv = dest.with_name(dest.stem + ".converting" + dest.suffix)
                    try:
                        convert_media(src, conv, target_ext)
                        os.replace(conv, dest)
                    finally:
                        if conv.exists():
                            conv.unlink()
            return _check_min_size(dest, min_size) or "downloaded"

        video_source = task["source_format"]
        audio_source = task["audio_format"]
        with tempfile.TemporaryDirectory(dir=outdir) as tmpdir:
            vsrc = Path(tmpdir) / f"video.{video_source.get('ext', 'mp4')}"
            asrc = Path(tmpdir) / f"audio.{audio_source.get('ext', 'm4a')}"
            status_v = download_call(
                video_source["url"],
                vsrc,
                label,
                user_agent=video_source.get("user_agent"),
            )
            if status_v == "filtered":
                return "filtered"
            status_a = download_call(
                audio_source["url"],
                asrc,
                label + " (audio)",
                user_agent=audio_source.get("user_agent"),
            )
            if status_a == "filtered":
                return "filtered"
            conv = dest.with_name(dest.stem + ".converting" + dest.suffix)
            try:
                mux_media(vsrc, asrc, conv, target_ext)
                os.replace(conv, dest)
            finally:
                if conv.exists():
                    conv.unlink()
        return _check_min_size(dest, min_size) or "downloaded"

    def record(task, status):
        dest = task["dest"]
        video_id = task["video_id"]
        kind = "audio" if task["mode"] == "audio" else "video"
        if status == "downloaded":
            downloaded_files.append(str(dest))
            manifest_record(
                task["url"],
                "downloaded",
                kind=kind,
                media_id=video_id,
                dest=str(dest),
                size=dest.stat().st_size if dest.exists() else None,
            )
            if not json_mode:
                print(f"  saved: {dest}")
        elif status == "skipped":
            skipped_files.append(str(dest))
            manifest_record(
                task["url"],
                "skipped",
                kind=kind,
                media_id=video_id,
                dest=str(dest),
                size=dest.stat().st_size if dest.exists() else None,
            )
            if not json_mode:
                print(f"  skipped (exists): {dest}")
        elif status == "filtered":
            filtered_files.append(str(dest))
            manifest_record(
                task["url"],
                "filtered",
                kind=kind,
                media_id=video_id,
                dest=str(dest),
                reason="too small",
            )
            if not json_mode:
                print(f"  skipped (too small): {dest}")

    def handle_failure(task, exc):
        fail(task["url"], f"{task['label']}: {exc}")

    if parallel:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = {pool.submit(process, task): task for task in tasks}
            for future in as_completed(futures):
                task = futures[future]
                try:
                    status = future.result()
                except Exception as exc:
                    handle_failure(task, exc)
                else:
                    record(task, status)
    else:
        for task in tasks:
            try:
                status = process(task)
            except Exception as exc:
                handle_failure(task, exc)
            else:
                record(task, status)

    if manifest_path and not dry_run:
        try:
            write_manifest(manifest_path, manifest_entries)
        except OSError as exc:
            print(f"warning: could not write manifest: {exc}", file=sys.stderr)

    if json_mode:
        summary = {
            "dry_run": False,
            "downloaded": len(downloaded_files),
            "skipped": len(skipped_files),
            "filtered": len(filtered_files),
            "failed": len(failed_urls),
            "duplicates_skipped": duplicates,
            "files": downloaded_files,
            "skipped_files": skipped_files,
            "filtered_files": filtered_files,
            "planned": 0,
            "planned_files": [],
            "failed_urls": failed_urls,
            "errors": errors,
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print()
        parts = [f"{len(downloaded_files)} downloaded"]
        if skipped_files:
            parts.append(f"{len(skipped_files)} skipped")
        if filtered_files:
            parts.append(f"{len(filtered_files)} filtered")
        parts.append(f"{len(failed_urls)} failed")
        print(f"Done: {', '.join(parts)}.")
        if failed_urls:
            print("Failed URLs:")
            for url in failed_urls:
                print(f"  {url}")
    return 1 if failed_urls else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Download videos from YouTube (regular videos and Shorts).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "urls",
        nargs="*",
        help="YouTube URLs (regular videos or Shorts; or text containing them); reads stdin if omitted",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTDIR,
        help="output directory (default: downloads/ next to the script)",
    )
    parser.add_argument(
        "--audio-only",
        action="store_true",
        help="extract audio as mp3 only (requires ffmpeg in PATH)",
    )
    parser.add_argument(
        "--quality",
        metavar="HEIGHT",
        type=parse_quality,
        help="max video quality, e.g. 720 or 1080p (default: best available)",
    )
    parser.add_argument(
        "--list-formats",
        action="store_true",
        help="list available formats for each URL and exit",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=parse_jobs,
        default=4,
        metavar="N",
        help="number of parallel downloads (default: 4)",
    )
    parser.add_argument(
        "--template",
        type=validate_template,
        default=DEFAULT_TEMPLATE,
        metavar="TEMPLATE",
        help=(
            "filename template (default: %(default)s); "
            "placeholders: {username}, {id}, {title}, {date}, {width}, "
            "{height}, {ext}, {type}"
        ),
    )
    parser.add_argument(
        "-i",
        "--input",
        action="append",
        type=Path,
        metavar="FILE",
        help="read URLs from FILE (one per line; can be repeated)",
    )
    parser.add_argument(
        "--channel",
        action="append",
        metavar="CHANNEL",
        help="download recent videos and Shorts from a channel (e.g. @MrBeast; repeatable)",
    )
    parser.add_argument(
        "--limit",
        type=parse_limit,
        default=20,
        metavar="N",
        help="max videos to inspect per --channel (default: 20)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would be downloaded without saving files",
    )
    parser.add_argument(
        "--min-size",
        type=parse_size,
        metavar="SIZE",
        help="skip files smaller than SIZE (e.g. 500KB, 10MB)",
    )
    parser.add_argument(
        "--format",
        type=parse_format,
        metavar="FORMAT",
        help="convert output: mp4, mkv, webm, mov, avi, or mp3 (audio only)",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        metavar="FILE",
        help="append JSON-lines run history to FILE",
    )
    parser.add_argument(
        "--cookie-file",
        type=Path,
        metavar="FILE",
        help="load YouTube/Google cookies from a Netscape cookies.txt file",
    )
    parser.add_argument(
        "--cookies-from-browser",
        type=str.lower,
        choices=("firefox", "chrome", "chromium", "brave", "edge"),
        metavar="BROWSER",
        help="load YouTube/Google cookies from a local browser",
    )
    parser.add_argument(
        "--retries",
        type=parse_limit,
        default=3,
        metavar="N",
        help="retries for rate-limited API requests (default: 3)",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="skip files that already exist instead of overwriting them",
    )
    parser.add_argument(
        "--proxy",
        metavar="URL",
        help="HTTP(S) proxy URL, e.g. http://127.0.0.1:8080",
    )
    parser.add_argument(
        "--cookie",
        metavar="STRING",
        help="YouTube cookies for login-gated videos, e.g. 'SID=...; HSID=...'",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="machine-readable JSON output (with --list-formats or downloads)",
    )
    args = parser.parse_args(argv)

    fmt = args.format
    audio_only = args.audio_only or fmt == "mp3"
    if args.audio_only and fmt in VIDEO_FORMATS:
        parser.error("--audio-only cannot be combined with a video --format")

    channels = [name.strip() for name in (args.channel or []) if name.strip()]
    raw_chunks = []
    if args.input:
        try:
            raw_chunks.extend(read_input_files(args.input))
        except YTError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    raw_chunks.extend(args.urls)

    if not raw_chunks and not channels and not args.list_formats and sys.stdin.isatty():
        return interactive_loop(args)

    if raw_chunks:
        urls = collect_urls(raw_chunks)
    elif not channels and not args.list_formats:
        urls = collect_urls([])
    else:
        urls = []

    if not urls and not channels:
        print(
            "No YouTube URLs found. Pass URLs as arguments or pipe them on stdin.",
            file=sys.stderr,
        )
        return 2

    if args.list_formats:
        if not urls:
            print(
                "No YouTube URLs found. Pass URLs as arguments or pipe them on stdin.",
                file=sys.stderr,
            )
            return 2
        try:
            return list_formats(urls, args)
        except YTError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    try:
        return run_batch(urls, args, channels=channels)
    except YTError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _menu_input(label: str):
    try:
        return input(paint(213, f"  {label} ")).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _value_input(label: str):
    try:
        return input(paint(213, f"  {label}: ")).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _current_format_label(args) -> str:
    fmt = getattr(args, "format", None)
    if fmt:
        return fmt
    if getattr(args, "audio_only", False):
        return "mp3"
    return "original"


def _cookie_status(args) -> str:
    if getattr(args, "cookie", None):
        return "string"
    path = getattr(args, "cookie_file", None)
    if path:
        return f"file: {path}"
    browser = getattr(args, "cookies_from_browser", None)
    if browser:
        return f"browser: {browser}"
    return "none"


def _settings_summary(args) -> str:
    quality = getattr(args, "quality", None)
    quality_label = f"{quality}p" if quality else "best"
    dry_run = "on" if getattr(args, "dry_run", False) else "off"
    return (
        f"  active: {_current_format_label(args)} · quality {quality_label}"
        f" · dry-run {dry_run}"
    )


def _interactive_cookies(args) -> bool:
    while True:
        print()
        print(paint(245, f"  cookies: {_cookie_status(args)}"))
        print(paint(51, "  [1]") + "  Cookie string")
        print(paint(51, "  [2]") + "  Cookie file (Netscape format)")
        print(paint(51, "  [3]") + "  Cookies from browser")
        print(paint(51, "  [4]") + "  Clear cookies")
        print(paint(51, "  [5]") + "  Back")
        print()
        choice = _menu_input("cookies >")
        if choice is None:
            return False
        if choice in ("5", "b", "back", ""):
            return True
        if choice == "1":
            value = _value_input("Cookie string")
            if value is None:
                return False
            if value:
                args.cookie = value
                args.cookie_file = None
                args.cookies_from_browser = None
                print(paint(245, "  cookie string set."))
            continue
        if choice == "2":
            value = _value_input("Path to cookies.txt")
            if value is None:
                return False
            if value:
                path = Path(value).expanduser()
                try:
                    load_cookie_file(path)
                except YTError as exc:
                    print(paint(244, f"  {exc}"))
                    continue
                args.cookie_file = path
                args.cookie = None
                args.cookies_from_browser = None
                print(paint(245, f"  cookie file set: {path}"))
            continue
        if choice == "3":
            value = _value_input("Browser (firefox, chrome, chromium, brave, edge)")
            if value is None:
                return False
            browser = value.lower()
            if browser not in ("firefox", "chrome", "chromium", "brave", "edge"):
                print(paint(244, "  unsupported browser."))
                continue
            try:
                cookies_from_browser(browser)
            except YTError as exc:
                print(paint(244, f"  {exc}"))
                continue
            args.cookies_from_browser = browser
            args.cookie = None
            args.cookie_file = None
            print(paint(245, f"  browser cookies set: {browser}"))
            continue
        if choice == "4":
            args.cookie = None
            args.cookie_file = None
            args.cookies_from_browser = None
            print(paint(245, "  cookies cleared."))
            continue
        print(paint(244, "  Invalid choice — press 1-5."))


def _interactive_settings(args, defaults) -> bool:
    while True:
        output = getattr(args, "output", DEFAULT_OUTDIR)
        quality = getattr(args, "quality", None)
        template = getattr(args, "template", DEFAULT_TEMPLATE)
        manifest = getattr(args, "manifest", None)
        min_size = getattr(args, "min_size", None)
        rows = [
            ("1", "Output folder", str(output)),
            ("2", "Video quality", f"{quality}p" if quality else "best"),
            ("3", "Output format", _current_format_label(args)),
            ("4", "Audio only", "on" if getattr(args, "audio_only", False) else "off"),
            (
                "5",
                "Minimum file size",
                format_bytes(min_size) if min_size is not None else "none",
            ),
            ("6", "Filename template", template),
            (
                "7",
                "Skip existing",
                "on" if getattr(args, "skip_existing", False) else "off",
            ),
            ("8", "Dry run", "on" if getattr(args, "dry_run", False) else "off"),
            ("9", "Parallel jobs", str(getattr(args, "jobs", 4))),
            (
                "10",
                "Proxy",
                str(getattr(args, "proxy", None) or "none"),
            ),
            ("11", "Cookies", _cookie_status(args)),
            (
                "12",
                "Manifest file",
                str(manifest) if manifest else "off",
            ),
            (
                "13",
                "JSON output",
                "on" if getattr(args, "json", False) else "off",
            ),
            ("14", "API retries", str(getattr(args, "retries", 3))),
            ("15", "Channel item limit", str(getattr(args, "limit", 20))),
            ("16", "Reset settings", ""),
            ("17", "Back", ""),
        ]
        print()
        for number, label, value in rows:
            line = paint(51, f"  [{number}]".ljust(7)) + f"  {label:<20}"
            if value:
                line += "  " + paint(245, value)
            print(line)
        print()
        choice = _menu_input("settings >")
        if choice is None:
            return False
        if choice in ("17", "b", "back", ""):
            return True
        if choice == "1":
            value = _value_input("Output folder")
            if value is None:
                return False
            if value:
                args.output = Path(value).expanduser()
            continue
        if choice == "2":
            value = _value_input("Max video quality (e.g. 720; 'none' for best)")
            if value is None:
                return False
            if not value:
                continue
            if value.lower() in ("none", "best"):
                args.quality = None
                continue
            try:
                args.quality = parse_quality(value)
            except argparse.ArgumentTypeError as exc:
                print(paint(244, f"  {exc}"))
            continue
        if choice == "3":
            print(paint(245, "  formats: mp4 mkv webm mov avi · mp3 · original"))
            value = _value_input("Output format")
            if value is None:
                return False
            if not value:
                continue
            if value.lower() in ("none", "original"):
                args.format = None
                continue
            try:
                fmt = parse_format(value)
            except argparse.ArgumentTypeError as exc:
                print(paint(244, f"  {exc}"))
                continue
            args.format = fmt
            if fmt in VIDEO_FORMATS:
                args.audio_only = False
            continue
        if choice == "4":
            if getattr(args, "audio_only", False):
                args.audio_only = False
                if getattr(args, "format", None) == "mp3":
                    args.format = None
            else:
                args.audio_only = True
                if getattr(args, "format", None) in VIDEO_FORMATS:
                    args.format = None
            continue
        if choice == "5":
            value = _value_input("Minimum file size (e.g. 500KB, 10MB; 'none' to clear)")
            if value is None:
                return False
            if not value:
                continue
            if value.lower() in ("none", "off"):
                args.min_size = None
                continue
            try:
                args.min_size = parse_size(value)
            except argparse.ArgumentTypeError as exc:
                print(paint(244, f"  {exc}"))
            continue
        if choice == "6":
            print(paint(245, "  placeholders: {username} {id} {title} {date} {width} {height} {ext} {type}"))
            value = _value_input("Filename template (or 'default')")
            if value is None:
                return False
            if not value:
                continue
            if value.lower() == "default":
                args.template = DEFAULT_TEMPLATE
                continue
            try:
                args.template = validate_template(value)
            except argparse.ArgumentTypeError as exc:
                print(paint(244, f"  {exc}"))
            continue
        if choice == "7":
            args.skip_existing = not bool(getattr(args, "skip_existing", False))
            continue
        if choice == "8":
            args.dry_run = not bool(getattr(args, "dry_run", False))
            continue
        if choice == "9":
            value = _value_input("Parallel jobs")
            if value is None:
                return False
            if not value:
                continue
            try:
                args.jobs = parse_jobs(value)
            except argparse.ArgumentTypeError as exc:
                print(paint(244, f"  {exc}"))
            continue
        if choice == "10":
            value = _value_input("Proxy URL (or 'none' to clear)")
            if value is None:
                return False
            if not value:
                continue
            args.proxy = None if value.lower() in ("none", "off") else value
            continue
        if choice == "11":
            if not _interactive_cookies(args):
                return False
            continue
        if choice == "12":
            value = _value_input("Manifest path (or 'off')")
            if value is None:
                return False
            if not value:
                continue
            if value.lower() in ("none", "off"):
                args.manifest = None
            else:
                args.manifest = Path(value).expanduser()
            continue
        if choice == "13":
            args.json = not bool(getattr(args, "json", False))
            continue
        if choice == "14":
            value = _value_input("API retries")
            if value is None:
                return False
            if not value:
                continue
            try:
                args.retries = parse_limit(value)
            except argparse.ArgumentTypeError as exc:
                print(paint(244, f"  {exc}"))
            continue
        if choice == "15":
            value = _value_input("Max videos per channel")
            if value is None:
                return False
            if not value:
                continue
            try:
                args.limit = parse_limit(value)
            except argparse.ArgumentTypeError as exc:
                print(paint(244, f"  {exc}"))
            continue
        if choice == "16":
            for name, value in defaults.items():
                setattr(args, name, value)
            print(paint(245, "  settings reset."))
            continue
        print(paint(244, "  Invalid choice — press 1-17."))


def interactive_loop(args) -> int:
    print_banner()
    defaults = {
        name: getattr(args, name, value)
        for name, value in SETTING_DEFAULTS.items()
    }

    def run_download(urls=None, channels=None):
        print()
        try:
            run_batch(urls or [], args, channels=channels)
        except KeyboardInterrupt:
            print("\n" + paint(244, "  Download interrupted."))
        except YTError as exc:
            print(paint(244, f"  failed: {exc}"))
        print()

    while True:
        print(paint(51, "  [1]") + "  Download a single URL")
        print(paint(51, "  [2]") + "  Download multiple links")
        print(paint(51, "  [3]") + "  Download a channel's recent uploads")
        print(paint(51, "  [4]") + "  List available formats")
        print(paint(51, "  [5]") + "  Download links from a file")
        print(paint(51, "  [6]") + "  Settings")
        print(paint(51, "  [7]") + "  Quit")
        print()
        print(paint(245, _settings_summary(args)))
        choice = _menu_input("ytxtractor >")
        if choice is None:
            return 0

        if choice == "7":
            print(paint(245, "  Extractor offline."))
            return 0
        if choice == "1":
            value = _value_input("Paste URL (video or Shorts)")
            if value is None:
                return 0
            urls = collect_urls([value])
            if not urls:
                print(paint(244, "  No YouTube URLs found in that input."))
                continue
            run_download(urls)
            continue
        if choice == "2":
            print(paint(245, "  Paste links (one per line, blank line to start):"))
            lines = []
            try:
                while True:
                    line = input()
                    if not line.strip():
                        break
                    lines.append(line)
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            urls = collect_urls(lines)
            if not urls:
                print(paint(244, "  No YouTube URLs found in that input."))
                continue
            run_download(urls)
            continue
        if choice == "3":
            value = _value_input("Channel (e.g. @MrBeast)")
            if value is None:
                return 0
            channel = value.strip()
            if not channel:
                print(paint(244, "  Channel cannot be empty."))
                continue
            run_download(channels=[channel])
            continue
        if choice == "4":
            value = _value_input("Paste URL (video or Shorts)")
            if value is None:
                return 0
            urls = collect_urls([value])
            if not urls:
                print(paint(244, "  No YouTube URLs found in that input."))
                continue
            print()
            try:
                list_formats(urls, args)
            except KeyboardInterrupt:
                print("\n" + paint(244, "  Interrupted."))
            except YTError as exc:
                print(paint(244, f"  failed: {exc}"))
            print()
            continue
        if choice == "5":
            value = _value_input("Path to file of URLs")
            if value is None:
                return 0
            if not value:
                print(paint(244, "  Path cannot be empty."))
                continue
            try:
                chunks = read_input_files([value])
            except YTError as exc:
                print(paint(244, f"  {exc}"))
                continue
            urls = collect_urls(chunks)
            if not urls:
                print(paint(244, "  No YouTube URLs found in that file."))
                continue
            run_download(urls)
            continue
        if choice == "6":
            if not _interactive_settings(args, defaults):
                return 0
            continue
        print(paint(244, "  Invalid choice — press 1-7."))


if __name__ == "__main__":
    sys.exit(main())
