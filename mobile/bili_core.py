# B 站音视频下载核心逻辑（由 mobile/sync_core.py 从项目根目录 bili_core.py 自动复制，请勿直接修改）
# 修改请改根目录那份，然后执行：python mobile/sync_core.py
"""B 站音视频下载核心逻辑（与界面完全解耦，可单独调用）。

职责：
1. 从任意文本中识别 B 站链接/短链/BV 号/Av 号；
2. 解析视频信息与可用清晰度（视频流 / 音频流）；
3. 扫码或粘贴 Cookie 登录，登录后可获得 1080P+ / 大会员清晰度；
4. 通过 yt-dlp 下载视频（自动合并音视频）或音频（m4a / 转 MP3）。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

import requests

try:
    import yt_dlp
    from yt_dlp.utils import DownloadError
except Exception:  # pragma: no cover - 依赖缺失时给出可读错误
    yt_dlp = None

    class DownloadError(Exception):
        pass


UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)
WEB_HEADERS = {
    "User-Agent": UA,
    "Referer": "https://www.bilibili.com/",
    "Origin": "https://www.bilibili.com",
}

if getattr(sys, "frozen", False):
    # PyInstaller 打出来的 exe：数据/下载目录跟着 exe 走，而不是解包出的临时目录
    ROOT_DIR = Path(sys.executable).resolve().parent
else:
    ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
DEFAULT_DOWNLOAD_DIR = ROOT_DIR / "downloads"
ACCOUNT_FILE = DATA_DIR / "account.json"
COOKIE_FILE = DATA_DIR / "cookies.txt"

BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
AV_RE = re.compile(r"(?:^|[^0-9A-Za-z])av(\d{1,12})", re.I)
URL_RE = re.compile(r"https?://[^\s\u4e00-\u9fa5\"'<>]+", re.I)
SHORT_HOSTS = ("b23.tv", "bili2233.cn", "b23.wtf")
LINK_HOSTS = ("bilibili.com", "bilibili.tv", "b23.tv", "acg.tv", "bili2233.cn")


class BiliError(Exception):
    """面向用户的解析/下载错误。"""


# --------------------------------------------------------------------------- #
# 数据模型
# --------------------------------------------------------------------------- #
@dataclass
class Stream:
    """一条可下载的流（视频流或音频流）。"""

    fmt_id: str
    kind: str  # "video" | "audio"
    label: str  # 展示文案，如 "1080P H.264"
    height: int = 0
    fps: float = 0
    ext: str = ""
    filesize: int = 0
    vcodec: str = ""
    acodec: str = ""
    codec: str = ""  # H.264 / H.265 / AV1 / ...
    abr: float = 0
    tbr: float = 0
    has_audio: bool = False  # 视频流是否自带音轨（渐进流）
    url: str = ""  # 直链（小窗预览用，交给 ffmpeg 直接裁片段）

    @property
    def size_text(self) -> str:
        return format_size(self.filesize) if self.filesize else "--"


@dataclass
class Page:
    """一个分 P（单 P 视频也视作 1 个分 P）。"""

    index: int
    title: str
    duration: int
    url: str
    streams: list[Stream] = field(default_factory=list)

    @property
    def videos(self) -> list[Stream]:
        return [s for s in self.streams if s.kind == "video"]

    @property
    def audios(self) -> list[Stream]:
        return [s for s in self.streams if s.kind == "audio"]


@dataclass
class VideoInfo:
    bvid: str
    title: str
    uploader: str
    cover: str
    duration: int
    desc: str
    webpage_url: str
    pages: list[Page] = field(default_factory=list)
    kind: str = "single"  # single | pages（多 P） | favlist（收藏夹/合集列表）

    @property
    def is_multi(self) -> bool:
        return len(self.pages) > 1


def format_size(num: float) -> str:
    if not num or num <= 0:
        return "--"
    units = ("B", "KB", "MB", "GB", "TB")
    idx = 0
    while num >= 1024 and idx < len(units) - 1:
        num /= 1024.0
        idx += 1
    return f"{num:.1f} {units[idx]}" if idx else f"{int(num)} B"


def format_duration(seconds: float) -> str:
    seconds = int(seconds or 0)
    if seconds <= 0:
        return "--:--"
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def safe_filename(name: str, limit: int = 90) -> str:
    """把标题变成安全的文件名（Windows 非法字符替换掉）。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name or "").strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:limit].strip() or "bilibili_download")


# --------------------------------------------------------------------------- #
# 链接处理
# --------------------------------------------------------------------------- #
def extract_link(text: str) -> Optional[str]:
    """从任意文本（分享文案、整段聊天记录）中提取 B 站链接或视频号。"""
    if not text:
        return None
    match = URL_RE.search(text)
    if match:
        url = match.group(0).rstrip("，。、）)】》>\"'")
        host = url.split("//", 1)[-1].split("/", 1)[0].lower()
        if any(h in host for h in LINK_HOSTS):
            return url
        # 不是 B 站链接时继续尝试 BV / av 号
    bv = BV_RE.search(text)
    if bv:
        return f"https://www.bilibili.com/video/{bv.group(1)}"
    av = AV_RE.search(text)
    if av:
        return f"https://www.bilibili.com/video/av{av.group(1)}"
    if match:  # 兜底：把看起来像链接的东西交给 yt-dlp 判断
        return match.group(0)
    return None


def resolve_short_link(url: str, timeout: int = 15) -> str:
    """展开 b23.tv 之类的短链。"""
    host = url.split("//", 1)[-1].split("/", 1)[0].lower()
    if not any(h in host for h in SHORT_HOSTS):
        return url
    try:
        resp = requests.get(url, headers=WEB_HEADERS, timeout=timeout, allow_redirects=True)
        if resp.url:
            return resp.url
    except requests.RequestException as exc:
        raise BiliError(f"短链展开失败：{exc}") from exc
    return url


def normalize_url(text: str) -> str:
    """把用户输入整理成可解析的完整地址。"""
    url = extract_link(text)
    if not url:
        raise BiliError("没找到 B 站链接，请粘贴形如 https://www.bilibili.com/video/BV1xx411c7mD 的地址")
    url = url.strip()
    if url.startswith("bilibili://"):
        url = "https://" + url[len("bilibili://") :]
    if not url.startswith("http"):
        url = "https://" + url
    url = resolve_short_link(url)
    # 统一成 https，去掉跟踪参数（保留 p / ep 这类关键参数）
    url = re.sub(r"^http://", "https://", url)
    return url


# --------------------------------------------------------------------------- #
# 账号（Cookie）管理
# --------------------------------------------------------------------------- #
class BiliAccount:
    """本地 Cookie 账号，用于获取更高清晰度。"""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.file = self.data_dir / "account.json"
        self.cookie_path = self.data_dir / "cookies.txt"
        self.cookies: dict[str, str] = {}
        self.saved_at: float = 0.0
        self.load()

    # -- 持久化 ------------------------------------------------------------
    def load(self) -> None:
        try:
            raw = json.loads(self.file.read_text("utf-8"))
            self.cookies = {str(k): str(v) for k, v in (raw.get("cookies") or {}).items()}
            self.saved_at = float(raw.get("saved_at") or 0)
        except (OSError, ValueError):
            self.cookies, self.saved_at = {}, 0.0

    def save(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "saved_at": time.time(), "cookies": self.cookies}
        self.file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
        try:  # 尽量收紧权限（Windows 上不保证生效）
            os.chmod(self.file, 0o600)
        except OSError:
            pass
        self.saved_at = payload["saved_at"]
        self._write_netscape()

    def logout(self) -> None:
        self.cookies = {}
        for path in (self.file, self.cookie_path):
            try:
                path.unlink()
            except OSError:
                pass

    # -- Cookie 处理 -------------------------------------------------------
    @property
    def logged_in(self) -> bool:
        return bool(self.cookies.get("SESSDATA"))

    def cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.cookies.items())

    def set_cookie_string(self, text: str) -> None:
        """解析浏览器复制出来的 Cookie 请求头。"""
        cookies: dict[str, str] = {}
        for part in re.split(r"[;\n\r]+", text or ""):
            part = part.strip()
            if not part or "=" not in part:
                continue
            key, value = part.split("=", 1)
            key, value = key.strip(), value.strip().strip('"')
            if key:
                cookies[key] = value
        if not cookies.get("SESSDATA"):
            raise BiliError("Cookie 里没有找到 SESSDATA，请确认复制的是完整的 Cookie 请求头")
        self.cookies = cookies
        self.save()

    def cookiefile(self) -> Optional[str]:
        """给 yt-dlp 用的 Netscape 格式 Cookie 文件。"""
        if not self.logged_in:
            return None
        self._write_netscape()
        return str(self.cookie_path)

    def _write_netscape(self) -> None:
        if not self.cookies:
            return
        expires = int(time.time()) + 180 * 86400
        lines = ["# Netscape HTTP Cookie File", "# generated by bili-music-downloader", ""]
        for key, value in self.cookies.items():
            lines.append(f".bilibili.com\tTRUE\t/\tFALSE\t{expires}\t{key}\t{value}")
        self.cookie_path.write_text("\n".join(lines) + "\n", "utf-8")

    # -- 账号信息 ----------------------------------------------------------
    def fetch_profile(self) -> Optional[dict]:
        if not self.logged_in:
            return None
        try:
            resp = requests.get(
                "https://api.bilibili.com/x/web-interface/nav",
                headers={**WEB_HEADERS, "Cookie": self.cookie_header()},
                timeout=15,
            )
            data = (resp.json() or {}).get("data") or {}
        except (requests.RequestException, ValueError):
            return None
        if not data.get("isLogin"):
            return None
        vip = data.get("vipStatus") == 1
        return {
            "uname": data.get("uname") or "已登录",
            "mid": data.get("mid") or "",
            "level": (data.get("level_info") or {}).get("current_level", 0),
            "vip": vip,
            "vip_label": (data.get("vip_label") or {}).get("text") or ("大会员" if vip else ""),
            "face": data.get("face") or "",
        }


# --------------------------------------------------------------------------- #
# 扫码登录
# --------------------------------------------------------------------------- #
@dataclass
class QRLogin:
    key: str
    url: str
    image: Any = None  # PIL.Image


QR_PENDING = 86101
QR_SCANNED = 86090
QR_EXPIRED = 86038


def qr_generate() -> QRLogin:
    """申请登录二维码。"""
    try:
        resp = requests.get(
            "https://passport.bilibili.com/x/passport-login/web/qrcode/generate",
            headers=WEB_HEADERS,
            timeout=15,
        )
        payload = resp.json() or {}
    except (requests.RequestException, ValueError) as exc:
        raise BiliError(f"获取登录二维码失败：{exc}") from exc
    if payload.get("code") != 0:
        raise BiliError(f"获取登录二维码失败：{payload.get('message')}")
    data = payload["data"]
    qr = QRLogin(key=data["qrcode_key"], url=data["url"])
    try:
        import qrcode  # 延迟导入，非必需依赖

        img = qrcode.make(qr.url)
        qr.image = img.get_image() if hasattr(img, "get_image") else img
    except Exception:
        qr.image = None
    return qr


def qr_poll(key: str) -> tuple[int, str, dict[str, str]]:
    """轮询扫码状态。返回 (状态码, 提示文案, cookie 字典)。"""
    try:
        session = requests.Session()
        resp = session.get(
            "https://passport.bilibili.com/x/passport-login/web/qrcode/poll",
            params={"qrcode_key": key, "source": "main-fe-header"},
            headers=WEB_HEADERS,
            timeout=15,
        )
        payload = resp.json() or {}
    except (requests.RequestException, ValueError) as exc:
        return -1, f"网络异常：{exc}", {}

    code = ((payload.get("data") or {}).get("code"))
    message = (payload.get("data") or {}).get("message") or ""
    if code == 0:
        cookies: dict[str, str] = {}
        for c in session.cookies:
            cookies[c.name] = c.value
        # 部分情况下 Cookie 只出现在回调 URL 的查询参数里
        redirect = (payload.get("data") or {}).get("url") or ""
        if "?" in redirect:
            from urllib.parse import parse_qs, urlparse

            query = parse_qs(urlparse(redirect).query)
            for key_name in ("SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5", "sid"):
                if key_name in query and not cookies.get(key_name):
                    cookies[key_name] = query[key_name][0]
        return 0, "登录成功", cookies
    if code == QR_PENDING:
        return QR_PENDING, "等待扫码", {}
    if code == QR_SCANNED:
        return QR_SCANNED, "已扫码，请在手机上确认", {}
    if code == QR_EXPIRED:
        return QR_EXPIRED, "二维码已失效，请刷新", {}
    return code or -1, message or "未识别的状态", {}


# --------------------------------------------------------------------------- #
# 解析
# --------------------------------------------------------------------------- #
def _best_note(fmt: dict) -> str:
    note = (fmt.get("format_note") or "").strip()
    height = fmt.get("height") or 0
    fps = fmt.get("fps") or 0
    if not note:
        note = f"{height}P" if height else (fmt.get("format") or "")
    note = re.sub(r"^(高清|超清|蓝光|流畅|标清)\s*", "", note).strip()
    if fps and fps >= 50:
        note = f"{note} {int(fps)}fps"
    return note or "未知清晰度"


def codec_name(vcodec: str) -> str:
    """把 yt-dlp 的编码串归一成用户看得懂的名字。"""
    v = (vcodec or "").lower()
    if v.startswith("avc") or v.startswith("h264"):
        return "H.264"
    if v.startswith("hev") or v.startswith("hvc") or "hevc" in v:
        return "H.265"
    if v.startswith("av01"):
        return "AV1"
    if v.startswith("vp9") or v.startswith("vp09"):
        return "VP9"
    return (vcodec or "").split(".")[0].upper() or "未知"


def _parse_streams(info: dict) -> list[Stream]:
    streams: list[Stream] = []
    seen: set[str] = set()
    for fmt in info.get("formats") or []:
        fid = str(fmt.get("format_id") or "")
        if not fid or fid in seen:
            continue
        if fmt.get("ext") == "mhtml":
            continue
        vcodec = str(fmt.get("vcodec") or "none")
        acodec = str(fmt.get("acodec") or "none")
        has_video = vcodec != "none"
        has_audio = acodec != "none"
        if not has_video and not has_audio:
            continue
        seen.add(fid)
        filesize = fmt.get("filesize") or fmt.get("filesize_approx") or 0
        if has_video:
            codec = codec_name(vcodec)
            label = _best_note(fmt)
            if not label.endswith(codec):
                label = f"{label} {codec}".strip()
            streams.append(
                Stream(
                    fmt_id=fid,
                    kind="video",
                    label=label,
                    height=int(fmt.get("height") or 0),
                    fps=float(fmt.get("fps") or 0),
                    ext=str(fmt.get("ext") or ""),
                    filesize=int(filesize),
                    vcodec=vcodec,
                    acodec=acodec,
                    codec=codec,
                    tbr=float(fmt.get("tbr") or 0),
                    has_audio=has_audio,
                    url=str(fmt.get("url") or ""),
                )
            )
        else:
            abr = float(fmt.get("abr") or 0)
            label = f"{int(abr)} kbps" if abr else (fmt.get("format_note") or "音频")
            if "flac" in acodec.lower() or "flac" in str(fmt.get("format_note", "")).lower():
                label = "无损 FLAC"
            elif "ec-3" in acodec.lower() or "dolby" in str(fmt.get("format_note", "")).lower():
                label = "杜比全景声"
            streams.append(
                Stream(
                    fmt_id=fid,
                    kind="audio",
                    label=label,
                    ext=str(fmt.get("ext") or "m4a"),
                    filesize=int(filesize),
                    acodec=acodec,
                    abr=abr,
                    tbr=float(fmt.get("tbr") or 0),
                    url=str(fmt.get("url") or ""),
                )
            )
    # 视频按清晰度倒序，音频按码率倒序
    videos = sorted(
        [s for s in streams if s.kind == "video"],
        key=lambda s: (s.height, s.fps, s.tbr, s.has_audio),
        reverse=True,
    )
    audios = sorted([s for s in streams if s.kind == "audio"], key=lambda s: (s.abr, s.tbr), reverse=True)
    return videos + audios


def _ydl_opts(account: Optional[BiliAccount], **extra) -> dict:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _NullLogger(),
        "http_headers": WEB_HEADERS,
        "socket_timeout": 20,
        "nocheckcertificate": True,
    }
    cookie = account.cookiefile() if account else None
    if cookie:
        opts["cookiefile"] = cookie
    opts.update(extra)
    return opts


class _NullLogger:
    def debug(self, msg: str) -> None:  # noqa: D401
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        pass


def _friendly_error(exc: Exception) -> str:
    text = str(exc)
    mapping = {
        "This video is for premium members only": "该视频需要大会员，请登录大会员账号后重试",
        "This video is available for premium": "该视频需要大会员，请登录大会员账号后重试",
        "requires payment": "该视频为付费内容，当前账号无权访问",
        "Video not found": "视频不存在或已删除",
        "404": "视频不存在或已删除",
        "HTTP Error 412": "请求被风控拦截（412），稍后再试或登录账号",
        "Unsupported URL": "这个链接暂不支持解析",
    }
    for key, msg in mapping.items():
        if key.lower() in text.lower():
            return msg
    first = text.strip().splitlines()[0] if text.strip() else "未知错误"
    return re.sub(r"^ERROR:\s*", "", first)[:300]


def probe(text: str, account: Optional[BiliAccount] = None) -> VideoInfo:
    """解析链接，返回视频信息与可用清晰度。"""
    if yt_dlp is None:
        raise BiliError("缺少 yt-dlp 依赖（pip install yt-dlp）")
    url = normalize_url(text)
    opts = _ydl_opts(account, skip_download=True, extract_flat=False)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except DownloadError as exc:
        raise BiliError(_friendly_error(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise BiliError(_friendly_error(exc)) from exc
    if not info:
        raise BiliError("解析失败：没有拿到任何视频信息")

    entries = info.get("entries")
    if info.get("_type") in ("playlist", "multi_video") and entries:
        entries = [e for e in entries if e]
        first = entries[0]
        pages = []
        for idx, entry in enumerate(entries, start=1):
            pages.append(
                Page(
                    index=idx,
                    title=str(entry.get("title") or f"P{idx}"),
                    duration=int(entry.get("duration") or 0),
                    url=str(entry.get("webpage_url") or entry.get("url") or url),
                    streams=_parse_streams(entry),
                )
            )
        title = str(info.get("title") or first.get("title") or "未命名")
        is_favlist = bool(re.search(r"favlist|/medialist/(?:detail|play)/|/list/|/series/", url))
        kind = "favlist" if is_favlist else ("pages" if len(pages) > 1 else "single")
        video = VideoInfo(
            bvid=re.sub(r"_p\d+$", "", str(first.get("id") or "")),
            title=title,
            uploader=str(first.get("uploader") or info.get("uploader") or ""),
            cover=str(first.get("thumbnail") or info.get("thumbnail") or ""),
            duration=int(first.get("duration") or 0),
            desc=str(info.get("description") or ""),
            webpage_url=str(info.get("webpage_url") or url),
            pages=pages,
            kind=kind,
        )
    else:
        video = VideoInfo(
            bvid=str(info.get("id") or ""),
            title=str(info.get("title") or "未命名"),
            uploader=str(info.get("uploader") or ""),
            cover=str(info.get("thumbnail") or ""),
            duration=int(info.get("duration") or 0),
            desc=str(info.get("description") or ""),
            webpage_url=str(info.get("webpage_url") or url),
            pages=[
                Page(
                    index=1,
                    title=str(info.get("title") or "未命名"),
                    duration=int(info.get("duration") or 0),
                    url=str(info.get("webpage_url") or url),
                    streams=_parse_streams(info),
                )
            ],
        )
    if not video.pages or not video.pages[0].streams:
        raise BiliError("解析失败：没有找到可下载的音视频流")
    return video


# --------------------------------------------------------------------------- #
# ffmpeg 支持
# --------------------------------------------------------------------------- #
FFMPEG_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"


def _is_proxy_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "proxy" in text or "tunnel" in text


def _open_stream(url: str) -> requests.Response:
    """流式请求，按需降级：忽略证书 / 绕过系统代理（公司网、加速器常见）。"""
    attempts = [
        {},
        {"verify": False},
        {"proxies": {"http": None, "https": None}},
        {"verify": False, "proxies": {"http": None, "https": None}},
    ]
    last: Optional[Exception] = None
    for extra in attempts:
        resp = None
        try:
            resp = requests.get(url, headers={"User-Agent": UA}, stream=True, timeout=60, **extra)
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            last = exc
            if resp is not None:
                resp.close()
    raise last or BiliError("无法连接下载服务器")



def clip_preview(
    video: Stream,
    audio: Optional[Stream],
    out_path: Path,
    seconds: int = 120,
) -> Path:
    """用 ffmpeg 直接从直链裁出开头 N 秒（音视频一起），供小窗预览。

    比"先整段下载再播放"快得多：实测 20 秒片段约 1 秒、1.5MB。
    """
    ffmpeg_dir = find_ffmpeg()
    if not ffmpeg_dir:
        raise BiliError("预览需要 ffmpeg，请先点右上角安装")
    exe = Path(ffmpeg_dir) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    header = (
        "Referer: https://www.bilibili.com\r\n"
        f"User-Agent: {WEB_HEADERS.get('User-Agent', 'Mozilla/5.0')}\r\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(exe), "-hide_banner", "-loglevel", "error", "-y",
           "-headers", header, "-i", video.url]
    if audio is not None and audio.url and not video.has_audio:
        cmd += ["-headers", header, "-i", audio.url]
    cmd += ["-t", str(seconds), "-c", "copy", "-movflags", "+faststart", str(out_path)]

    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0 or not out_path.exists() or out_path.stat().st_size < 4096:
        detail = (proc.stderr or "").strip().splitlines()
        raise BiliError("裁取预览片段失败：" + (detail[-1] if detail else "未知错误"))
    return out_path


def ensure_on_path(folder: Optional[str]) -> None:
    """把 ffmpeg 目录临时加入 PATH。

    yt-dlp 的 FFmpegFD.available() 会用不带参数的 FFmpegPostProcessor() 判断，
    忽略 ffmpeg_location、只认 PATH；不加这一步，按范围下载（小窗预览）会误报缺 ffmpeg。
    """
    if not folder:
        return
    current = os.environ.get("PATH", "")
    parts = current.split(os.pathsep)
    if folder in parts:
        return
    os.environ["PATH"] = folder + os.pathsep + current


def find_ffmpeg() -> Optional[str]:
    """返回 ffmpeg 所在目录（yt-dlp 需要目录而不是 exe 路径）。"""
    candidates = []
    override = os.environ.get("BILI_FFMPEG_DIR")
    if override:
        candidates.append(Path(override))
    candidates += [
        DATA_DIR / "ffmpeg" / "bin",
        ROOT_DIR / "ffmpeg" / "bin",
        ROOT_DIR / "ffmpeg",
    ]
    exe = shutil.which("ffmpeg")
    if exe:
        return str(Path(exe).parent)
    for folder in candidates:
        if (folder / "ffmpeg.exe").exists() or (folder / "ffmpeg").exists():
            return str(folder)
    try:  # 极简方案：imageio-ffmpeg 自带的静态二进制
        import imageio_ffmpeg

        return str(Path(imageio_ffmpeg.get_ffmpeg_exe()).parent)
    except Exception:
        return None


def download_ffmpeg(progress: Optional[Callable[[float, str], None]] = None) -> str:
    """下载静态编译的 ffmpeg（约 100 MB），用于合并音视频与转 MP3。"""
    target = DATA_DIR / "ffmpeg"
    exe_dir = target / "bin"
    exe_dir.mkdir(parents=True, exist_ok=True)
    tmp_zip = DATA_DIR / "ffmpeg.zip"
    resp = _open_stream(FFMPEG_URL)
    try:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with tmp_zip.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                if not chunk:
                    continue
                fh.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total, f"下载 ffmpeg {format_size(done)} / {format_size(total)}")
    finally:
        resp.close()
    if progress:
        progress(0.99, "解压 ffmpeg…")
    with zipfile.ZipFile(tmp_zip) as zf:
        for member in zf.namelist():
            name = Path(member).name
            if name in ("ffmpeg.exe", "ffprobe.exe"):
                with zf.open(member) as src, (exe_dir / name).open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    try:
        tmp_zip.unlink()
    except OSError:
        pass
    if not (exe_dir / "ffmpeg.exe").exists():
        raise BiliError("ffmpeg 解压失败")
    if progress:
        progress(1.0, "ffmpeg 就绪")
    return str(exe_dir)


# --------------------------------------------------------------------------- #
# 下载
# --------------------------------------------------------------------------- #
@dataclass
class DownloadSpec:
    title: str
    url: str
    outdir: Path
    mode: str  # "video" | "audio" | "mp3"
    video_id: str = ""  # 选中的视频流 format_id
    audio_id: str = ""  # 选中的音频流 format_id
    account: Optional[BiliAccount] = None
    page_label: str = ""

    def format_selector(self) -> str:
        if self.mode == "video":
            vid = self.video_id or "bv*"
            aud = self.audio_id or "ba"
            # 渐进流（自带音轨）时不需要再合并音频
            if not self.video_id:
                return f"{vid}+{aud}/bv*/b"
            return f"{vid}+{aud}/{vid}/bv*+ba/b"
        aud = self.audio_id or "ba"
        return f"{aud}/ba/b"


class Downloader:
    """单个任务的下载执行器（在子线程里跑）。"""

    def __init__(
        self,
        spec: DownloadSpec,
        on_progress: Optional[Callable[[dict], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.spec = spec
        self.on_progress = on_progress or (lambda _d: None)
        self.on_log = on_log or (lambda _m: None)
        self._parts: dict[str, float] = {}
        self._expected = 2 if ("+" in spec.format_selector() and spec.mode == "video") else 1
        self.result_path: Optional[str] = None
        self._cancelled = False

    # -- 回调 --------------------------------------------------------------
    def _hook(self, d: dict) -> None:
        if self._cancelled:
            raise yt_dlp.utils.DownloadCancelled("用户取消下载")
        status = d.get("status")
        info = d.get("info_dict") or {}
        fmt_id = str(info.get("format_id") or "?")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            pct = (done / total) if total else 0.0
            self._parts[fmt_id] = max(self._parts.get(fmt_id, 0.0), min(pct, 1.0))
            overall = sum(self._parts.values()) / max(self._expected, len(self._parts), 1)
            self.on_progress(
                {
                    "pct": min(overall, 1.0),
                    "speed": d.get("speed") or 0,
                    "eta": d.get("eta") or 0,
                    "stage": self._stage_name(info),
                    "received": done,
                    "total": total,
                }
            )
        elif status == "finished":
            self._parts[fmt_id] = 1.0
            overall = sum(self._parts.values()) / max(self._expected, len(self._parts), 1)
            self.on_progress(
                {"pct": min(overall, 1.0), "speed": 0, "eta": 0, "stage": "下载完成，正在处理…"}
            )

    @staticmethod
    def _stage_name(info: dict) -> str:
        vcodec = str(info.get("vcodec") or "none")
        acodec = str(info.get("acodec") or "none")
        if vcodec != "none" and acodec == "none":
            return "正在下载视频流"
        if vcodec == "none":
            return "正在下载音频流"
        return "正在下载"

    def cancel(self) -> None:
        self._cancelled = True

    # -- 主流程 ------------------------------------------------------------
    def run(self) -> Optional[str]:
        if yt_dlp is None:
            raise BiliError("缺少 yt-dlp 依赖（pip install yt-dlp）")
        spec = self.spec
        outdir = Path(spec.outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        ffmpeg_dir = find_ffmpeg()
        ensure_on_path(ffmpeg_dir)
        if spec.mode in ("video", "mp3") and not ffmpeg_dir:
            raise BiliError("未找到 ffmpeg，无法合并音视频 / 转码。请点击界面右下角“下载 ffmpeg”")

        opts: dict[str, Any] = {
            "outtmpl": str(outdir / f"{safe_filename(spec.title)}.%(ext)s"),
            "format": spec.format_selector(),
            "progress_hooks": [self._hook],
            "windowsfilenames": True,
            "restrictfilenames": False,
            "concurrent_fragment_downloads": 4,
            "retries": 5,
            "fragment_retries": 5,
            "overwrites": True,
            "noplaylist": True,
        }
        if ffmpeg_dir:
            opts["ffmpeg_location"] = ffmpeg_dir
        if spec.mode == "video":
            opts["merge_output_format"] = "mp4"
        if spec.mode == "mp3":
            opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "320",
                }
            ]
        ydl_opts = _ydl_opts(spec.account, **opts)

        def _pp_hook(status: dict) -> None:
            if status.get("status") == "started":
                self.on_progress({"pct": 0.99, "speed": 0, "eta": 0, "stage": "正在转码…"})

        opts["postprocessor_hooks"] = [_pp_hook]
        self.on_log(f"开始下载：{spec.title}")

        path: Optional[str] = None
        use_direct = False
        for attempt in range(2):
            attempt_opts = dict(ydl_opts)
            if use_direct:
                attempt_opts["proxy"] = ""
            try:
                with yt_dlp.YoutubeDL(attempt_opts) as ydl:
                    info = ydl.extract_info(spec.url, download=True)
                    downloads = info.get("requested_downloads") or [{}]
                    path = downloads[0].get("filepath") or ydl.prepare_filename(info)
                break
            except Exception as exc:  # noqa: BLE001 - yt-dlp 的异常类型很多
                if self._cancelled:
                    raise BiliError("已取消") from exc
                if attempt == 0 and _is_proxy_error(exc):
                    self.on_log("代理连接失败，已切换直连重试…")
                    self._parts.clear()
                    use_direct = True
                    continue
                if isinstance(exc, BiliError):
                    raise
                raise BiliError(_friendly_error(exc)) from exc

        final = Path(path)
        if spec.mode == "mp3":
            candidate = final.with_suffix(".mp3")
            if candidate.exists():
                final = candidate
        if not final.exists():
            matches = sorted(outdir.glob(f"{final.stem.split('.')[0]}*"))
            if matches:
                final = matches[-1]
        self.result_path = str(final)
        self.on_progress({"pct": 1.0, "speed": 0, "eta": 0, "stage": "已完成"})
        self.on_log(f"完成：{final}")
        return self.result_path
