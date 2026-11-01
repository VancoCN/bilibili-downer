"""B 站音视频下载器 —— 移动端（Kivy）版本。

与桌面版共用 bili_core.py：解析、清晰度、登录、下载逻辑完全一致，
这里只负责手机上的界面（竖屏、触摸友好）。

桌面调试：python mobile/main.py
打包安卓：见 mobile/README.md
"""

from __future__ import annotations

import os
import sys
import threading
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
for candidate in (str(HERE), str(PARENT)):
    if (Path(candidate) / "bili_core.py").exists() and candidate not in sys.path:
        sys.path.insert(0, candidate)

from kivy.app import App  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.core.clipboard import Clipboard  # noqa: E402
from kivy.core.text import LabelBase  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from kivy.metrics import dp, sp  # noqa: E402
from kivy.uix.boxlayout import BoxLayout  # noqa: E402
from kivy.uix.button import Button  # noqa: E402
from kivy.uix.gridlayout import GridLayout  # noqa: E402
from kivy.uix.image import AsyncImage  # noqa: E402
from kivy.uix.label import Label  # noqa: E402
from kivy.uix.popup import Popup  # noqa: E402
from kivy.uix.progressbar import ProgressBar  # noqa: E402
from kivy.uix.scrollview import ScrollView  # noqa: E402
from kivy.uix.spinner import Spinner  # noqa: E402
from kivy.uix.textinput import TextInput  # noqa: E402

import bili_core as core  # noqa: E402
from bili_core import (  # noqa: E402
    BiliAccount,
    BiliError,
    Downloader,
    DownloadSpec,
    format_duration,
    format_size,
)

# --------------------------------------------------------------------------- #
# 主题与字体
# --------------------------------------------------------------------------- #
BG = (0.058, 0.066, 0.09, 1)
CARD = (0.09, 0.101, 0.137, 1)
TEXT = (0.906, 0.914, 0.949, 1)
MUTED = (0.541, 0.564, 0.651, 1)
ACCENT = (0.984, 0.447, 0.6, 1)
OK = (0.306, 0.796, 0.561, 1)
ERR = (1.0, 0.42, 0.506, 1)
FIELD = (0.071, 0.078, 0.11, 1)

ON_ANDROID = hasattr(sys, "getandroidapilevel")


def register_cjk_font() -> str | None:
    """找一个能显示中文的字体并覆盖默认字体（Kivy 自带 Roboto 没有中文）。"""
    candidates = [
        HERE / "assets" / "NotoSansSC-Regular.otf",
        Path("/system/fonts/NotoSansCJK-Regular.ttc"),
        Path("/system/fonts/NotoSansSC-Regular.otf"),
        Path("/system/fonts/DroidSansFallback.ttf"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/msyh.ttf"),
        Path("C:/Windows/Fonts/simhei.ttf"),
    ]
    for path in candidates:
        if not path.exists():
            continue
        try:
            LabelBase.register(name="Roboto", fn_regular=str(path))
            return str(path)
        except Exception:
            continue
    return None


FONT_PATH = register_cjk_font()


def storage_root() -> Path:
    """可写的应用数据目录（安卓上放在应用私有外部目录）。"""
    override = os.environ.get("BILI_DATA_DIR")
    if override:
        return Path(override)
    if ON_ANDROID:
        try:
            from android.storage import app_storage_path  # type: ignore

            return Path(app_storage_path())
        except Exception:
            pass
        try:
            from android.storage import primary_external_storage_path  # type: ignore

            return Path(primary_external_storage_path()) / "Android" / "data" / "bilidl"
        except Exception:
            return Path("/sdcard/bilidl")
    return PARENT / "data"


def download_root() -> Path:
    override = os.environ.get("BILI_DOWNLOAD_DIR")
    if override:
        path = Path(override)
    elif not ON_ANDROID:
        path = PARENT / "downloads"
    else:
        path = _android_public_dir()
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        path = storage_root() / "downloads"
        path.mkdir(parents=True, exist_ok=True)
    return path


def _android_public_dir() -> Path:
    """优先用公共 Download 目录，不可写则退回应用私有目录。"""
    try:
        from android.storage import primary_external_storage_path  # type: ignore

        base = Path(primary_external_storage_path()) / "Download" / "BiliDL"
        base.mkdir(parents=True, exist_ok=True)
        probe = base / ".write_test"
        probe.write_text("1", "utf-8")
        probe.unlink()
        return base
    except Exception:
        return storage_root() / "downloads"


def setup_android_ffmpeg() -> None:
    """让 bili_core.find_ffmpeg 认识手机上的 ffmpeg 位置。"""
    if not ON_ANDROID:
        return
    for folder in (storage_root() / "ffmpeg", storage_root() / "ffmpeg" / "bin"):
        if (folder / "ffmpeg").exists():
            os.environ["BILI_FFMPEG_DIR"] = str(folder)
            return


# --------------------------------------------------------------------------- #
# 小控件
# --------------------------------------------------------------------------- #
def flat_button(text: str, bg=CARD, fg=TEXT, height=dp(46), **kwargs) -> Button:
    return Button(
        text=text,
        size_hint_y=None,
        height=height,
        background_normal="",
        background_down="",
        background_color=bg,
        color=fg,
        font_size=sp(15),
        **kwargs,
    )


def small_label(text: str, color=MUTED, size=sp(12), height=dp(20)) -> Label:
    label = Label(
        text=text,
        color=color,
        font_size=size,
        size_hint_y=None,
        height=height,
        halign="left",
        valign="middle",
    )
    label.bind(size=lambda w, _v: setattr(w, "text_size", (w.width, w.height)))
    return label


def spinner(text: str = "—") -> Spinner:
    return Spinner(
        text=text,
        values=[text],
        size_hint_y=None,
        height=dp(36),
        background_normal="",
        background_color=FIELD,
        color=TEXT,
        font_size=sp(13),
    )


# --------------------------------------------------------------------------- #
# 主界面
# --------------------------------------------------------------------------- #
class BiliRoot(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=dp(10), spacing=dp(8), **kwargs)
        setup_android_ffmpeg()
        self.data_dir = storage_root()
        self.account = BiliAccount(self.data_dir)
        self.info = None
        self.busy = False
        self.mode = "video"
        self._build()
        self._check_env()
        self._refresh_account()

    # -- 界面 --------------------------------------------------------------
    def _build(self) -> None:
        header = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(8))
        title = Label(text="B 站下载器", color=TEXT, font_size=sp(19), bold=True, halign="left", valign="middle")
        title.bind(size=lambda w, _v: setattr(w, "text_size", w.size))
        header.add_widget(title)
        self.account_btn = flat_button("未登录", bg=CARD, height=dp(34), size_hint_x=None, width=dp(104))
        self.account_btn.bind(on_release=lambda *_: self.open_login())
        header.add_widget(self.account_btn)
        self.add_widget(header)

        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        self.url_input = TextInput(
            hint_text="粘贴 B 站链接 / BV 号",
            multiline=False,
            background_color=FIELD,
            foreground_color=TEXT,
            cursor_color=ACCENT,
            hint_text_color=MUTED,
            padding=[dp(10), dp(12)],
            font_size=sp(14),
        )
        self.url_input.bind(on_text_validate=lambda *_: self.start_parse())
        row.add_widget(self.url_input)
        paste = flat_button("粘贴", bg=CARD, size_hint_x=None, width=dp(66))
        paste.bind(on_release=lambda *_: self.paste_clipboard())
        row.add_widget(paste)
        self.add_widget(row)

        self.parse_btn = flat_button("解析链接", bg=ACCENT, fg=(1, 1, 1, 1), height=dp(46))
        self.parse_btn.bind(on_release=lambda *_: self.start_parse())
        self.add_widget(self.parse_btn)

        self.hint = small_label("支持视频、多 P、b23.tv 短链", color=MUTED, height=dp(18))
        self.add_widget(self.hint)

        scroll = ScrollView(size_hint_y=1)
        content = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        content.bind(minimum_height=content.setter("height"))

        self.cover = AsyncImage(
            source="",
            size_hint_y=None,
            height=0,
            opacity=0,
            allow_stretch=True,
            keep_ratio=True,
        )
        content.add_widget(self.cover)

        self.title_label = Label(
            text="尚未解析",
            color=TEXT,
            font_size=sp(15),
            bold=True,
            size_hint_y=None,
            height=dp(46),
            halign="left",
            valign="middle",
            text_size=(Window.width - dp(40), dp(46)),
        )
        content.add_widget(self.title_label)

        self.meta_label = small_label("—", color=MUTED, height=dp(18))
        content.add_widget(self.meta_label)

        grid = GridLayout(cols=2, size_hint_y=None, height=dp(158), spacing=dp(6))
        self.page_spinner = spinner("等待解析")
        self.quality_spinner = spinner("等待解析")
        self.codec_spinner = spinner("自动")
        self.audio_spinner = spinner("等待解析")
        for text, widget in (
            ("分 P", self.page_spinner),
            ("清晰度", self.quality_spinner),
            ("编码", self.codec_spinner),
            ("音轨", self.audio_spinner),
        ):
            grid.add_widget(small_label(text, color=MUTED, height=dp(36)))
            grid.add_widget(widget)
        self.page_spinner.bind(text=lambda *_: self._on_page_change())
        self.quality_spinner.bind(text=lambda *_: self._refresh_codecs())
        content.add_widget(grid)

        modes = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        self.mode_buttons = {}
        for key, text in (("video", "视频 MP4"), ("audio", "音频 M4A"), ("mp3", "音频 MP3")):
            btn = flat_button(text, bg=CARD, height=dp(42))
            btn.bind(on_release=lambda _b, k=key: self.set_mode(k))
            self.mode_buttons[key] = btn
            modes.add_widget(btn)
        content.add_widget(modes)

        self.path_label = small_label("保存到：—", color=MUTED, height=dp(18))
        content.add_widget(self.path_label)

        self.start_btn = flat_button("开始下载", bg=OK, fg=(0.03, 0.1, 0.07, 1), height=dp(48))
        self.start_btn.bind(on_release=lambda *_: self.start_download())
        content.add_widget(self.start_btn)

        scroll.add_widget(content)
        self.add_widget(scroll)

        self.progress = ProgressBar(max=1000, value=0, size_hint_y=None, height=dp(10))
        self.add_widget(self.progress)

        self.status = small_label("就绪", color=MUTED, height=dp(20))
        self.add_widget(self.status)

        self.log_view = TextInput(
            readonly=True,
            background_color=FIELD,
            foreground_color=MUTED,
            font_size=sp(11),
            size_hint_y=None,
            height=dp(92),
            padding=[dp(8), dp(6)],
        )
        self.add_widget(self.log_view)

        self.set_mode("video")
        self._update_path()

    # -- 基础交互 ----------------------------------------------------------
    def log(self, message: str) -> None:
        Clock.schedule_once(lambda _dt: self._append_log(message))

    def _append_log(self, message: str) -> None:
        self.log_view.text = (self.log_view.text + "\n" + message).strip()[-1400:]

    def status_text(self, text: str, color=MUTED) -> None:
        def _apply(_dt):
            self.status.text = text
            self.status.color = color

        Clock.schedule_once(_apply)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        for key, btn in self.mode_buttons.items():
            btn.background_color = ACCENT if key == mode else CARD
            btn.color = (1, 1, 1, 1) if key == mode else TEXT
        needs_video = mode == "video"
        self.quality_spinner.disabled = not needs_video
        self.codec_spinner.disabled = not needs_video
        self._update_path()

    def _update_path(self) -> None:
        try:
            self.path_label.text = f"保存到：{download_root()}"
        except Exception as exc:  # noqa: BLE001
            self.path_label.text = f"保存到：不可用（{exc}）"

    def paste_clipboard(self) -> None:
        try:
            text = Clipboard.paste() or ""
        except Exception:
            text = ""
        if not text:
            self.status_text("剪贴板为空", ERR)
            return
        self.url_input.text = text.strip()
        self.start_parse()

    def _refresh_account(self) -> None:
        if self.account.logged_in:
            self.account_btn.text = "已登录"
            threading.Thread(target=self._load_profile, daemon=True).start()
        else:
            self.account_btn.text = "未登录"

    def _load_profile(self) -> None:
        profile = self.account.fetch_profile()
        if profile:
            text = profile["uname"] + (" 大会员" if profile.get("vip") else "")
            Clock.schedule_once(lambda _dt: setattr(self.account_btn, "text", text[:10]))
        elif self.account.logged_in:
            Clock.schedule_once(lambda _dt: setattr(self.account_btn, "text", "登录失效"))

    def open_login(self) -> None:
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        box.add_widget(
            Label(
                text="粘贴浏览器 Cookie（需含 SESSDATA）\n登录后可取 1080P / 大会员清晰度",
                color=TEXT,
                font_size=sp(13),
                size_hint_y=None,
                height=dp(54),
                halign="center",
            )
        )
        cookie_input = TextInput(
            hint_text="SESSDATA=...; bili_jct=...; DedeUserID=...",
            background_color=FIELD,
            foreground_color=TEXT,
            hint_text_color=MUTED,
            font_size=sp(12),
            size_hint_y=None,
            height=dp(118),
        )
        box.add_widget(cookie_input)
        actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        cancel = flat_button("取消", bg=CARD, height=dp(44))
        save = flat_button("保存", bg=ACCENT, fg=(1, 1, 1, 1), height=dp(44))
        actions.add_widget(cancel)
        actions.add_widget(save)
        box.add_widget(actions)

        popup = Popup(title="登录 B 站账号", content=box, size_hint=(0.92, None), height=dp(300))
        cancel.bind(on_release=lambda *_: popup.dismiss())

        def _save(*_):
            text = cookie_input.text.strip()
            if not text:
                return
            try:
                self.account.set_cookie_string(text)
            except BiliError as exc:
                self.status_text(str(exc), ERR)
                return
            popup.dismiss()
            self._refresh_account()
            self.log("账号已更新，重新解析可获得对应清晰度")

        save.bind(on_release=_save)
        popup.open()

    # -- 解析 --------------------------------------------------------------
    def start_parse(self) -> None:
        text = self.url_input.text.strip()
        if not text:
            self.status_text("请先粘贴 B 站链接", ERR)
            return
        if self.busy:
            return
        self.busy = True
        self.parse_btn.text = "解析中…"
        self.status_text("正在解析…")
        threading.Thread(target=self._parse_worker, args=(text,), daemon=True).start()

    def _parse_worker(self, text: str) -> None:
        try:
            info = core.probe(text, self.account)
        except BiliError as exc:
            Clock.schedule_once(lambda _dt, m=str(exc): self._parse_failed(m))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            Clock.schedule_once(lambda _dt, m=str(exc): self._parse_failed(f"解析出错：{m}"))
        else:
            Clock.schedule_once(lambda _dt, i=info: self._parse_done(i))

    def _parse_failed(self, message: str) -> None:
        self.busy = False
        self.parse_btn.text = "解析链接"
        self.status_text(message, ERR)
        self.log(f"解析失败：{message}")

    def _parse_done(self, info) -> None:
        self.busy = False
        self.info = info
        self.parse_btn.text = "重新解析"
        pages = len(info.pages)
        self.status_text(f"解析成功 · {pages} 个分 P" if pages > 1 else "解析成功", OK)
        self.log(f"解析成功：{info.title}（{pages} P）")
        self.title_label.text = info.title
        self.meta_label.text = " · ".join(
            part for part in (info.uploader or "未知 UP 主", format_duration(info.duration), info.bvid) if part
        )
        cover = info.cover or ""
        if cover.startswith("http://"):
            cover = "https://" + cover[len("http://") :]
        self.cover.source = cover
        self.cover.height = dp(150) if cover else 0
        self.cover.opacity = 1 if cover else 0

        self.page_spinner.values = [f"P{p.index} {p.title[:10]}" for p in info.pages] or ["—"]
        self.page_spinner.text = self.page_spinner.values[0]
        self.page_spinner.disabled = pages <= 1
        self._refresh_qualities()

    def current_page(self):
        if not self.info:
            return None
        try:
            index = self.page_spinner.values.index(self.page_spinner.text)
        except ValueError:
            index = 0
        return self.info.pages[min(index, len(self.info.pages) - 1)]

    def _on_page_change(self) -> None:
        self._refresh_qualities()

    @staticmethod
    def _height_text(stream) -> str:
        return f"{stream.height}P" + (f"{int(stream.fps)}" if stream.fps >= 50 else "")

    def _refresh_qualities(self) -> None:
        page = self.current_page()
        if page is None:
            return
        heights = []
        for stream in page.videos:
            text = self._height_text(stream)
            if text not in heights:
                heights.append(text)
        self.quality_spinner.values = heights or ["—"]
        self.quality_spinner.text = heights[0] if heights else "—"
        self.audio_spinner.values = [s.label for s in page.audios] or ["无独立音轨"]
        self.audio_spinner.text = self.audio_spinner.values[0]
        self._refresh_codecs()

    def _refresh_codecs(self) -> None:
        page = self.current_page()
        if page is None:
            return
        target = self.quality_spinner.text
        codecs = []
        for stream in page.videos:
            if self._height_text(stream) == target and stream.codec not in codecs:
                codecs.append(stream.codec)
        self.codec_spinner.values = ["自动"] + codecs
        if self.codec_spinner.text not in self.codec_spinner.values:
            self.codec_spinner.text = "自动"

    def _pick_streams(self, page):
        target_height = self.quality_spinner.text
        codec = self.codec_spinner.text
        videos = []
        for stream in page.videos:
            if self._height_text(stream) != target_height:
                continue
            if codec != "自动" and stream.codec != codec:
                continue
            videos.append(stream)
        video = sorted(videos, key=lambda s: (bool(s.has_audio), s.tbr), reverse=True)[0] if videos else None
        audio = None
        for stream in page.audios:
            if stream.label == self.audio_spinner.text:
                audio = stream
                break
        if audio is None and page.audios:
            audio = page.audios[0]
        return video, audio

    # -- 下载 --------------------------------------------------------------
    def start_download(self) -> None:
        page = self.current_page()
        if not page:
            self.status_text("请先解析链接", ERR)
            return
        if self.busy:
            return
        ffmpeg_dir = core.find_ffmpeg()
        if self.mode in ("video", "mp3") and not ffmpeg_dir:
            self.status_text("缺少 ffmpeg：视频合并 / MP3 转码不可用", ERR)
            self.log(
                "手机端没有 ffmpeg，可先下载 M4A 音频；"
                f"放置 arm64 ffmpeg 到 {storage_root() / 'ffmpeg'} 后重启即可解锁视频/MP3"
            )
            return
        video, audio = self._pick_streams(page)
        if self.mode == "video" and video is None:
            self.status_text("该分 P 没有可用视频流", ERR)
            return
        outdir = download_root()
        spec = DownloadSpec(
            title=self.info.title if len(self.info.pages) == 1 else f"{self.info.title} P{page.index}",
            url=page.url,
            outdir=outdir,
            mode=self.mode,
            video_id=video.fmt_id if video else "",
            audio_id=audio.fmt_id if audio else "",
            account=self.account,
            page_label=f"P{page.index}",
        )
        self.busy = True
        self.start_btn.text = "下载中…"
        self.progress.value = 0
        self.status_text("准备下载…")
        threading.Thread(target=self._download_worker, args=(spec,), daemon=True).start()

    def _download_worker(self, spec: DownloadSpec) -> None:
        try:
            path = Downloader(
                spec,
                lambda data: Clock.schedule_once(lambda _dt, d=dict(data): self._apply_progress(d)),
                self.log,
            ).run()
        except BiliError as exc:
            Clock.schedule_once(lambda _dt, m=str(exc): self._download_failed(m))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            Clock.schedule_once(lambda _dt, m=str(exc): self._download_failed(f"下载出错：{m}"))
        else:
            Clock.schedule_once(lambda _dt, p=path: self._download_done(p))

    def _apply_progress(self, data: dict) -> None:
        pct = float(data.get("pct") or 0)
        self.progress.value = int(pct * 1000)
        speed = data.get("speed") or 0
        eta = data.get("eta") or 0
        parts = [data.get("stage") or "下载中", f"{int(pct * 100)}%"]
        if speed:
            parts.append(f"{format_size(speed)}/s")
        if eta:
            parts.append(f"剩余 {format_duration(eta)}")
        self.status.text = " · ".join(parts)
        self.status.color = MUTED

    def _download_done(self, path: str) -> None:
        self.busy = False
        self.start_btn.text = "开始下载"
        self.progress.value = 1000
        name = os.path.basename(path) if path else "完成"
        self.status_text(f"完成：{name}", OK)
        self.log(f"完成：{path}")

    def _download_failed(self, message: str) -> None:
        self.busy = False
        self.start_btn.text = "开始下载"
        self.status_text(f"失败：{message[:38]}", ERR)
        self.log(f"失败：{message}")

    # -- 环境 --------------------------------------------------------------
    def _check_env(self) -> None:
        ffmpeg_dir = core.find_ffmpeg()
        if ffmpeg_dir:
            self.log(f"ffmpeg：{ffmpeg_dir}")
        else:
            self.log("未检测到 ffmpeg → 目前可下载 M4A 音频；视频/MP3 需放入 arm64 ffmpeg")


class BiliApp(App):
    title = "B 站下载器"

    def build(self):
        Window.clearcolor = BG
        if not FONT_PATH:
            print("警告：没有找到中文字体，界面可能显示为方框")
        return BiliRoot()

    def on_pause(self):
        return True


if __name__ == "__main__":
    BiliApp().run()
