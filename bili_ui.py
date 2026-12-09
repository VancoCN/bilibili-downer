"""B 站音视频下载器 —— PySide6 图形界面。

只做界面与线程调度，解析/下载逻辑全部在 bili_core 中。
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import requests
from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

try:  # QtMultimedia 在 PySide6-Addons 里，缺失时自动隐藏预览功能
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget

    MEDIA_AVAILABLE = True
except ImportError:  # pragma: no cover - 只在精简安装时走到
    MEDIA_AVAILABLE = False

import bili_core as core
from bili_core import (
    BiliAccount,
    BiliError,
    Downloader,
    DownloadSpec,
    Page,
    Stream,
    VideoInfo,
    format_duration,
    format_size,
)

MODE_VIDEO = "video"
MODE_AUDIO = "audio"
MODE_MP3 = "mp3"

CODEC_ORDER = {"H.264": 0, "H.265": 1, "AV1": 2, "VP9": 3}

PREVIEW_SECONDS = 120  # 小窗预览只取前 2 分钟

QSS = """
* { font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif; }
QWidget#root { background: #0f1117; }
QFrame#card { background: #171a23; border: 1px solid #232734; border-radius: 14px; }
QFrame#divider { background: #232734; max-height: 1px; border: none; }
QLabel { color: #e7e9f2; font-size: 13px; }
QLabel#appTitle { font-size: 19px; font-weight: 700; }
QLabel#subtitle { color: #8a90a6; font-size: 12px; }
QLabel#cardTitle { color: #9aa0b6; font-size: 12px; font-weight: 600; }
QLabel#muted { color: #8a90a6; font-size: 12px; }
QLabel#hint { color: #8a90a6; font-size: 12px; }
QLabel#hintError { color: #ff6b81; font-size: 12px; }
QLabel#hintOk { color: #4ecb8f; font-size: 12px; }
QLabel#videoTitle { font-size: 15px; font-weight: 600; }
QLabel#estLabel { color: #b98fa0; font-size: 12px; }
QLineEdit, QPlainTextEdit, QComboBox {
    background: #12141c; border: 1px solid #262b3a; border-radius: 9px;
    padding: 8px 10px; color: #e7e9f2; font-size: 13px;
    selection-background-color: #fb7299;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 1px solid #fb7299; }
QLineEdit:disabled, QComboBox:disabled { color: #5b6072; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: #12141c; border: 1px solid #262b3a; selection-background-color: #fb7299;
    color: #e7e9f2; outline: none; padding: 4px;
}
QPushButton {
    background: #1e2230; border: 1px solid #2a3040; border-radius: 9px;
    padding: 8px 14px; color: #dfe3ef; font-size: 13px;
}
QPushButton:hover { background: #262b3c; border-color: #3a4254; }
QPushButton:pressed { background: #1a1e2a; }
QPushButton:disabled { color: #5b6072; background: #171b26; border-color: #232734; }
QPushButton#primary { background: #fb7299; border: none; color: #ffffff; font-weight: 600; }
QPushButton#primary:hover { background: #ff85a8; }
QPushButton#primary:disabled { background: #4a2733; color: #a97f8c; }
QPushButton#chip { border-radius: 9px; padding: 8px 10px; }
QPushButton#chip:checked { background: #fb7299; border-color: #fb7299; color: #ffffff; font-weight: 600; }
QPushButton#warn { border-color: #6b4a2a; color: #f0b46b; }
QPushButton#warn:hover { border-color: #8a5f34; background: #2a2320; }
QListWidget { background: #12141c; border: 1px solid #262b3a; border-radius: 10px; padding: 4px; }
QListWidget::item { padding: 9px 10px; border-radius: 8px; color: #d6dae8; font-size: 12px; }
QListWidget::item:selected { background: #2a1e2b; color: #ffffff; }
QProgressBar { background: #222736; border: none; border-radius: 6px; max-height: 10px; min-height: 10px; }
QProgressBar::chunk { border-radius: 6px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #fb7299, stop:1 #ffa8c4); }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #2f3546; border-radius: 5px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #3b4254; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; width: 0; }
QStatusBar { background: #0f1117; color: #8a90a6; border-top: 1px solid #1e222d; }
QStatusBar::item { border: none; }
QToolTip { background: #1e2230; color: #e7e9f2; border: 1px solid #2a3040; padding: 6px; }
QCheckBox { color: #c9cede; font-size: 12px; }
QMessageBox { background: #171a23; }
"""


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
def card(title: str = "") -> tuple[QFrame, QVBoxLayout]:
    """创建一个圆角卡片，返回 (卡片, 内容布局)。"""
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(10)
    if title:
        label = QLabel(title)
        label.setObjectName("cardTitle")
        layout.addWidget(label)
    return frame, layout


class CoverLabel(QLabel):
    """圆角封面图，未加载时显示占位文字。"""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(212)
        self._pixmap: Optional[QPixmap] = None
        self._placeholder = "封面预览"
        self.setStyleSheet("background: #12141c; border-radius: 12px; color: #5b6072;")

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self._pixmap = None
        self.update()

    def set_image(self, data: bytes) -> None:
        pix = QPixmap()
        if pix.loadFromData(data):
            self._pixmap = pix
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(0, 0, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        painter.setClipPath(path)
        painter.fillRect(rect, QColor("#12141c"))
        if self._pixmap:
            scaled = self._pixmap.scaled(
                rect.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = rect.x() + (rect.width() - scaled.width()) // 2
            y = rect.y() + (rect.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        else:
            painter.setPen(QColor("#5b6072"))
            font = painter.font()
            font.setPointSize(11)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._placeholder)
        painter.end()


# --------------------------------------------------------------------------- #
# 后台线程
# --------------------------------------------------------------------------- #
class ParseWorker(QThread):
    ok = Signal(object)
    failed = Signal(str)

    def __init__(self, text: str, account: BiliAccount) -> None:
        super().__init__()
        self.text = text
        self.account = account

    def run(self) -> None:
        try:
            info = core.probe(self.text, self.account)
        except BiliError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"解析出错：{exc}")
        else:
            self.ok.emit(info)


class CoverWorker(QThread):
    done = Signal(bytes)

    def __init__(self, url: str) -> None:
        super().__init__()
        self.url = url

    def run(self) -> None:
        if not self.url:
            return
        candidates = [self.url]
        if self.url.startswith("http://"):
            candidates.append("https://" + self.url[len("http://") :])
        for url in candidates:
            try:
                resp = requests.get(url, headers=core.WEB_HEADERS, timeout=15)
                if resp.ok and resp.content:
                    self.done.emit(resp.content)
                    return
            except requests.RequestException:
                continue


class DownloadWorker(QThread):
    progress = Signal(dict)
    log = Signal(str)
    ok = Signal(str)
    failed = Signal(str)

    def __init__(self, spec: DownloadSpec) -> None:
        super().__init__()
        self.downloader = Downloader(spec, self.progress.emit, self.log.emit)

    def run(self) -> None:
        try:
            path = self.downloader.run()
        except BiliError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"下载出错：{exc}")
        else:
            self.ok.emit(path or "")

    def cancel(self) -> None:
        self.downloader.cancel()


class QRWorker(QThread):
    state = Signal(int, str)
    success = Signal(dict)

    def __init__(self, key: str) -> None:
        super().__init__()
        self.key = key
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        while not self._stop:
            code, message, cookies = core.qr_poll(self.key)
            if self._stop:
                return
            if code == 0:
                self.success.emit(cookies)
                return
            self.state.emit(code, message)
            if code == core.QR_EXPIRED:
                return
            for _ in range(20):
                if self._stop:
                    return
                self.msleep(100)


class FfmpegWorker(QThread):
    progress = Signal(float, str)
    ok = Signal(str)
    failed = Signal(str)

    def run(self) -> None:
        try:
            path = core.download_ffmpeg(lambda pct, msg: self.progress.emit(pct, msg))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"下载 ffmpeg 失败：{exc}")
        else:
            self.ok.emit(path)


class ProfileWorker(QThread):
    done = Signal(object)

    def __init__(self, account: BiliAccount) -> None:
        super().__init__()
        self.account = account

    def run(self) -> None:
        self.done.emit(self.account.fetch_profile())


# --------------------------------------------------------------------------- #
# 登录对话框
# --------------------------------------------------------------------------- #
class LoginDialog(QDialog):
    def __init__(self, account: BiliAccount, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.account = account
        self.qr: Optional[core.QRLogin] = None
        self.worker: Optional[QRWorker] = None
        self.profile: Optional[dict] = None

        self.setWindowTitle("登录 B 站账号")
        self.setFixedWidth(420)
        self.setStyleSheet(QSS)
        self._build()
        if self.account.logged_in:
            self._load_profile()
        else:
            self.refresh_qr()

    # -- 界面 --------------------------------------------------------------
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        title = QLabel("登录 B 站账号")
        title.setObjectName("appTitle")
        root.addWidget(title)
        desc = QLabel("登录后可使用 1080P / 1080P+ 清晰度；大会员账号可解锁 4K、HDR、杜比音轨。")
        desc.setObjectName("muted")
        desc.setWordWrap(True)
        root.addWidget(desc)

        self.qr_label = CoverLabel()
        self.qr_label.setFixedHeight(220)
        self.qr_label.setFixedWidth(220)
        self.qr_label.setStyleSheet("background: #ffffff; border-radius: 12px;")
        holder = QHBoxLayout()
        holder.addStretch(1)
        holder.addWidget(self.qr_label)
        holder.addStretch(1)
        root.addLayout(holder)

        self.status_label = QLabel("正在获取二维码…")
        self.status_label.setObjectName("hint")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        row = QHBoxLayout()
        self.refresh_btn = QPushButton("刷新二维码")
        self.refresh_btn.clicked.connect(self.refresh_qr)
        row.addWidget(self.refresh_btn)
        self.cookie_toggle = QPushButton("用 Cookie 登录")
        self.cookie_toggle.clicked.connect(self._toggle_cookie)
        row.addWidget(self.cookie_toggle)
        row.addStretch(1)
        self.logout_btn = QPushButton("退出登录")
        self.logout_btn.setObjectName("warn")
        self.logout_btn.clicked.connect(self._logout)
        self.logout_btn.setVisible(self.account.logged_in)
        row.addWidget(self.logout_btn)
        root.addLayout(row)

        self.cookie_box = QWidget()
        box = QVBoxLayout(self.cookie_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        tip = QLabel("在浏览器登录 bilibili.com，F12 → Network → 任意请求 → 复制 Cookie 请求头，粘贴到下面：")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        box.addWidget(tip)
        self.cookie_edit = QPlainTextEdit()
        self.cookie_edit.setPlaceholderText("SESSDATA=xxxx; bili_jct=xxxx; DedeUserID=xxxx; ...")
        self.cookie_edit.setFixedHeight(88)
        box.addWidget(self.cookie_edit)
        import_btn = QPushButton("导入并校验")
        import_btn.setObjectName("primary")
        import_btn.clicked.connect(self._import_cookie)
        box.addWidget(import_btn)
        self.cookie_box.setVisible(False)
        root.addWidget(self.cookie_box)

        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.reject)
        root.addWidget(close_btn)

    # -- 二维码 ------------------------------------------------------------
    def refresh_qr(self) -> None:
        self._stop_worker()
        self.qr_label.set_placeholder("正在生成二维码…")
        self.status_label.setText("正在获取二维码…")
        try:
            self.qr = core.qr_generate()
        except BiliError as exc:
            self.qr_label.set_placeholder("二维码不可用")
            self.status_label.setText(f"{exc}（可改用 Cookie 登录）")
            return
        if self.qr.image is not None:
            self._show_pil(self.qr.image)
        else:
            self.qr_label.set_placeholder("缺少 qrcode 依赖\n请用手机扫码：\n" + self.qr.url)
        self.status_label.setText("请用 B 站手机客户端扫码登录")
        self.worker = QRWorker(self.qr.key)
        self.worker.state.connect(self._on_qr_state)
        self.worker.success.connect(self._on_qr_success)
        self.worker.start()

    def _show_pil(self, image) -> None:
        image = image.convert("RGB")
        data = image.tobytes("raw", "RGB")
        qimg = QImage(data, image.width, image.height, image.width * 3, QImage.Format.Format_RGB888)
        pix = QPixmap.fromImage(qimg).scaled(
            200,
            200,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.qr_label._pixmap = pix  # noqa: SLF001 - 内部复用
        self.qr_label.update()

    def _on_qr_state(self, code: int, message: str) -> None:
        if code == core.QR_SCANNED:
            self.status_label.setText("已扫码，请在手机上点击确认")
        elif code == core.QR_EXPIRED:
            self.status_label.setText("二维码已失效，请点“刷新二维码”")
        elif code == core.QR_PENDING:
            self.status_label.setText("等待扫码…")
        else:
            self.status_label.setText(message or "等待扫码…")

    def _on_qr_success(self, cookies: dict) -> None:
        if not cookies:
            self.status_label.setText("登录失败：没有拿到凭证，请改用 Cookie 登录")
            return
        self.account.cookies = cookies
        self.account.save()
        self._load_profile()
        self.accept()

    def _stop_worker(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            self.worker.wait(1500)
            self.worker = None

    # -- Cookie / 账号 -----------------------------------------------------
    def _toggle_cookie(self) -> None:
        visible = not self.cookie_box.isVisible()
        self.cookie_box.setVisible(visible)
        if visible:
            self._stop_worker()
            self.refresh_btn.setEnabled(False)
            self.cookie_edit.setFocus()
        else:
            self.refresh_btn.setEnabled(True)

    def _import_cookie(self) -> None:
        text = self.cookie_edit.toPlainText().strip()
        if not text:
            self.status_label.setText("请先粘贴 Cookie")
            return
        backup = dict(self.account.cookies)
        try:
            self.account.set_cookie_string(text)
        except BiliError as exc:
            self.status_label.setText(str(exc))
            return
        profile = self.account.fetch_profile()
        if not profile:
            self.account.cookies = backup
            if backup:
                self.account.save()
            self.status_label.setText("Cookie 无效或已过期，请重新复制")
            return
        self.profile = profile
        self.accept()

    def _load_profile(self) -> None:
        self.profile = self.account.fetch_profile()
        if self.profile:
            vip = " · 大会员" if self.profile.get("vip") else ""
            self.status_label.setText(f"已登录：{self.profile['uname']}（Lv{self.profile.get('level', 0)}）{vip}")
            self.logout_btn.setVisible(True)
            self.refresh_btn.setVisible(False)
            self.qr_label.set_placeholder(self.profile.get("uname", "已登录"))
            self._stop_worker()
        else:
            self.status_label.setText("登录状态已失效，请重新扫码或粘贴 Cookie")
            self.logout_btn.setVisible(False)
            self.refresh_btn.setVisible(True)

    def _logout(self) -> None:
        self.account.logout()
        self.profile = None
        self.logout_btn.setVisible(False)
        self.refresh_btn.setVisible(True)
        self.refresh_btn.setEnabled(True)
        self.cookie_box.setVisible(False)
        self.refresh_qr()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._stop_worker()
        super().closeEvent(event)

    def done(self, result: int) -> None:  # noqa: D102
        self._stop_worker()
        super().done(result)


# --------------------------------------------------------------------------- #
# 队列任务
# --------------------------------------------------------------------------- #
@dataclass
class QueuedTask:
    spec: DownloadSpec
    item: QListWidgetItem
    status: str = "waiting"  # waiting / running / done / failed / canceled
    path: str = ""
    progress: float = 0.0
    mode_text: str = ""


# --------------------------------------------------------------------------- #
# 主窗口
# --------------------------------------------------------------------------- #
class VideoPreview(QWidget):
    """小窗播放器：播放本地音视频，带进度条、音量、关闭。"""

    closed = Signal()
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.video = QVideoWidget()
        self.video.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video.setMinimumHeight(150)
        self.video.setStyleSheet("background: #000000; border-radius: 12px;")
        layout.addWidget(self.video, 1)

        self.audio_hint = QLabel("♪ 音频播放中", self.video)
        self.audio_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.audio_hint.setStyleSheet("color: #8b90a3; font-size: 15px; background: transparent;")
        self.audio_hint.setVisible(False)

        self.player = QMediaPlayer(self)
        self.audio_out = QAudioOutput(self)
        self.audio_out.setVolume(0.75)
        self.player.setAudioOutput(self.audio_out)
        self.player.setVideoOutput(self.video)
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.errorOccurred.connect(self._on_error)
        self.player.mediaStatusChanged.connect(self._on_status)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)

        self.play_btn = QPushButton("❚❚")
        self.play_btn.setFixedSize(30, 26)
        self.play_btn.clicked.connect(self.toggle)
        bar.addWidget(self.play_btn)

        self.pos_slider = QSlider(Qt.Orientation.Horizontal)
        self.pos_slider.setRange(0, 1000)
        self.pos_slider.sliderMoved.connect(self._seek)
        bar.addWidget(self.pos_slider, 1)

        self.time_label = QLabel("0:00")
        self.time_label.setObjectName("muted")
        self.time_label.setFixedWidth(42)
        bar.addWidget(self.time_label)

        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(75)
        self.vol_slider.setFixedWidth(58)
        self.vol_slider.valueChanged.connect(lambda v: self.audio_out.setVolume(v / 100))
        bar.addWidget(self.vol_slider)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(26, 26)
        close_btn.clicked.connect(self.stop)
        bar.addWidget(close_btn)

        layout.addLayout(bar)

        self._seeking = False
        self.player.setAudioOutput(self.audio_out)

    # -- 对外 --------------------------------------------------------------
    def play_file(self, path: str) -> None:
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    def is_playing(self) -> bool:
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def toggle(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def stop(self) -> None:
        self.player.stop()
        self.player.setSource(QUrl())
        self.audio_hint.setVisible(False)
        self.closed.emit()

    # -- 事件 --------------------------------------------------------------
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.audio_hint.setGeometry(self.video.rect())

    def _on_position(self, pos: int) -> None:
        if not self._seeking and self.player.duration() > 0:
            self.pos_slider.setValue(int(pos * 1000 / self.player.duration()))
        self.time_label.setText(format_duration(pos / 1000))

    def _on_duration(self, dur: int) -> None:
        self.pos_slider.setRange(0, 1000)

    def _seek(self, value: int) -> None:
        self._seeking = True
        dur = self.player.duration()
        if dur > 0:
            self.player.setPosition(int(dur * value / 1000))
        self._seeking = False

    def _on_state(self, state) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_btn.setText("❚❚" if playing else "▶")

    def _on_status(self, status) -> None:
        if status in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
            QMediaPlayer.MediaStatus.BufferingMedia,
        ):
            self.audio_hint.setVisible(not self.player.hasVideo())

    def _on_error(self, _err, message: str) -> None:
        self.failed.emit(message or "无法播放该文件")


class PreviewWorker(QThread):
    """准备预览片源：优先用缓存，否则下最低清晰度并合并成小 mp4。"""

    progress = Signal(dict)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, info: VideoInfo, page: Page, account: BiliAccount) -> None:
        super().__init__()
        self.info = info
        self.page = page
        self.account = account

    def cache_dir(self) -> Path:
        folder = core.DATA_DIR / "preview"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def run(self) -> None:
        try:
            folder = self.cache_dir()
            name = f"{self.info.bvid}_p{self.page.index}"
            target = folder / f"{name}.mp4"
            if target.exists() and target.stat().st_size > 4096:
                self.done.emit(str(target))
                return

            if not self.page.videos:
                self.failed.emit("该分 P 没有视频流，无法预览画面")
                return
            video = min(self.page.videos, key=lambda s: s.height)
            audio = self.page.audios[0] if self.page.audios else None
            # 直接用 ffmpeg 从直链裁前 N 秒，比整段下载快一个数量级
            path = core.clip_preview(video, audio, target, PREVIEW_SECONDS)
            self._trim_cache(folder)
            self.done.emit(str(path))
        except BiliError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"预览准备失败：{exc}")

    @staticmethod
    def _trim_cache(folder: Path, keep: int = 12) -> None:
        try:
            files = sorted(folder.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in files[keep:]:
                old.unlink(missing_ok=True)
        except OSError:
            pass


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.account = BiliAccount()
        self.info: Optional[VideoInfo] = None
        self.parse_worker: Optional[ParseWorker] = None
        self.cover_worker: Optional[CoverWorker] = None
        self.worker: Optional[DownloadWorker] = None
        self.ffmpeg_worker: Optional[FfmpegWorker] = None
        self.preview_worker: Optional[PreviewWorker] = None
        self.tasks: list[QueuedTask] = []
        self.mode = MODE_VIDEO
        self.ffmpeg_dir: Optional[str] = core.find_ffmpeg()
        self._last_dir = str(core.DEFAULT_DOWNLOAD_DIR)

        self.setWindowTitle("B 站音视频下载器")
        self.resize(1180, 800)
        self.setMinimumSize(1040, 720)
        self.setAcceptDrops(True)
        self.setStyleSheet(QSS)
        self._build()
        self._load_settings()
        self._refresh_ffmpeg_chip()
        self._refresh_account_chip()
        self._log("就绪。粘贴 B 站链接后点击“解析”。")
        core.DEFAULT_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 16, 18, 10)
        outer.setSpacing(14)

        outer.addLayout(self._build_header())

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addWidget(self._build_left(), 0)
        body.addLayout(self._build_right(), 1)
        outer.addLayout(body, 1)

        status = self.statusBar()
        status.setSizeGripEnabled(False)
        self.status_left = QLabel("ffmpeg 检测中…")
        self.status_left.setObjectName("muted")
        status.addWidget(self.status_left)
        self.status_right = QLabel("yt-dlp " + (core.yt_dlp.version.__version__ if core.yt_dlp else "缺失"))
        self.status_right.setObjectName("muted")
        status.addPermanentWidget(self.status_right)

    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        box = QVBoxLayout()
        box.setSpacing(2)
        title = QLabel("B 站音视频下载器")
        title.setObjectName("appTitle")
        sub = QLabel("粘贴链接 · 解析清晰度 · 视频/音频下载")
        sub.setObjectName("subtitle")
        box.addWidget(title)
        box.addWidget(sub)
        row.addLayout(box)
        row.addStretch(1)

        self.ffmpeg_chip = QPushButton("ffmpeg")
        self.ffmpeg_chip.setObjectName("warn")
        self.ffmpeg_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ffmpeg_chip.clicked.connect(self._on_ffmpeg_chip)
        row.addWidget(self.ffmpeg_chip)

        self.account_chip = QPushButton("未登录")
        self.account_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.account_chip.clicked.connect(self._open_login)
        row.addWidget(self.account_chip)
        return row

    def _build_left(self) -> QWidget:
        frame, layout = card()
        frame.setFixedWidth(408)

        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("粘贴 B 站链接 / BV 号 / b23.tv 短链")
        self.url_edit.returnPressed.connect(self.start_parse)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.url_edit, 1)
        paste = QPushButton("粘贴")
        paste.setFixedWidth(64)
        paste.clicked.connect(self.paste_from_clipboard)
        row.addWidget(paste)
        layout.addLayout(row)

        self.parse_btn = QPushButton("解析链接")
        self.parse_btn.setObjectName("primary")
        self.parse_btn.setMinimumHeight(38)
        self.parse_btn.clicked.connect(self.start_parse)
        layout.addWidget(self.parse_btn)

        self.hint_label = QLabel("支持视频、多 P、收藏夹/合集链接，可直接拖入窗口")
        self.hint_label.setObjectName("hint")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

        self.media_stack = QStackedWidget()
        self.media_stack.setFixedHeight(212)
        self.cover = CoverLabel()
        self.media_stack.addWidget(self.cover)
        self.preview: Optional[VideoPreview] = None
        if MEDIA_AVAILABLE:
            self.preview = VideoPreview()
            self.preview.closed.connect(self._close_preview)
            self.preview.failed.connect(lambda m: self._set_hint(m, "err"))
            self.preview.player.playbackStateChanged.connect(self._sync_preview_btn)
            self.media_stack.addWidget(self.preview)
        layout.addWidget(self.media_stack)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(8)
        self.preview_btn = QPushButton("▶ 小窗预览")
        self.preview_btn.setFixedHeight(30)
        self.preview_btn.setEnabled(False)
        self.preview_btn.clicked.connect(self.start_preview)
        preview_row.addWidget(self.preview_btn)
        self.preview_tip = QLabel(
            "取最低清晰度前 2 分钟，缓存后秒开" if MEDIA_AVAILABLE else "需安装 PySide6-Addons 才能预览"
        )
        self.preview_tip.setObjectName("muted")
        preview_row.addWidget(self.preview_tip, 1)
        layout.addLayout(preview_row)

        self.title_label = QLabel("尚未解析")
        self.title_label.setObjectName("videoTitle")
        self.title_label.setWordWrap(True)
        self.title_label.setMinimumHeight(44)
        layout.addWidget(self.title_label)

        self.meta_label = QLabel("—")
        self.meta_label.setObjectName("muted")
        self.meta_label.setWordWrap(True)
        layout.addWidget(self.meta_label)

        self.desc_label = QLabel("")
        self.desc_label.setObjectName("muted")
        self.desc_label.setWordWrap(True)
        self.desc_label.setStyleSheet("border-top: 1px solid #232734; padding-top: 8px;")
        self.desc_label.setVisible(False)
        layout.addWidget(self.desc_label)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("muted")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        self.page_row = QWidget()
        page_layout = QHBoxLayout(self.page_row)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(8)
        page_label = QLabel("分 P")
        page_label.setObjectName("muted")
        page_layout.addWidget(page_label)
        self.page_combo = QComboBox()
        self.page_combo.currentIndexChanged.connect(self._on_page_changed)
        page_layout.addWidget(self.page_combo, 1)
        self.page_row.setVisible(False)
        layout.addWidget(self.page_row)

        self.all_pages_check = QCheckBox("下载全部分 P（逐个加入队列）")
        self.all_pages_check.setVisible(False)
        self.all_pages_check.toggled.connect(self._on_all_pages_toggled)
        layout.addWidget(self.all_pages_check)

        self.fav_panel = QWidget()
        fav_box = QVBoxLayout(self.fav_panel)
        fav_box.setContentsMargins(0, 0, 0, 0)
        fav_box.setSpacing(6)
        fav_head = QHBoxLayout()
        fav_head.setSpacing(8)
        self.fav_title = QLabel("收藏夹")
        self.fav_title.setObjectName("muted")
        fav_head.addWidget(self.fav_title)
        fav_head.addStretch(1)
        for text, width, state in (("全选", 48, True), ("全不选", 56, False)):
            btn = QPushButton(text)
            btn.setFixedHeight(24)
            btn.setFixedWidth(width)
            btn.clicked.connect(lambda _c=False, st=state: self._set_fav_checked(st))
            fav_head.addWidget(btn)
        fav_box.addLayout(fav_head)
        self.fav_list = QListWidget()
        self.fav_list.setFixedHeight(112)
        self.fav_list.itemChanged.connect(lambda *_: self._update_fav_title())
        fav_box.addWidget(self.fav_list)
        self.fav_panel.setVisible(False)
        layout.addWidget(self.fav_panel)

        layout.addStretch(1)
        tip = QLabel(
            "小贴士\n"
            "· 直接把链接或分享文案拖进窗口即可解析\n"
            "· 复制链接后点“粘贴”会自动开始解析\n"
            "· 双击队列里的任务可在小窗预览，右键可打开文件"
            "· 解析后点「小窗预览」可直接看片，不用先下载"
        )
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        tip.setStyleSheet("border-top: 1px solid #232734; padding-top: 10px;")
        self.tip_block = tip
        layout.addWidget(tip)
        return frame

    def _build_right(self) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(14)

        # ---------------- 下载设置 ----------------
        settings_card, sl = card("下载设置")
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for mode, text in ((MODE_VIDEO, "视频 MP4"), (MODE_AUDIO, "音频 M4A"), (MODE_MP3, "音频 MP3")):
            btn = QPushButton(text)
            btn.setObjectName("chip")
            btn.setCheckable(True)
            btn.setMinimumHeight(34)
            btn.clicked.connect(lambda _c=False, m=mode: self.set_mode(m))
            self.mode_group.addButton(btn)
            mode_row.addWidget(btn, 1)
            setattr(self, f"mode_btn_{mode}", btn)
        self.mode_btn_video.setChecked(True)
        sl.addLayout(mode_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.addWidget(self._dim("清晰度"), 0, 0)
        self.quality_combo = QComboBox()
        self.quality_combo.setMinimumWidth(140)
        self.quality_combo.currentIndexChanged.connect(self._on_quality_changed)
        grid.addWidget(self.quality_combo, 0, 1)
        grid.addWidget(self._dim("编码"), 0, 2)
        self.codec_combo = QComboBox()
        self.codec_combo.setMinimumWidth(130)
        self.codec_combo.currentIndexChanged.connect(lambda _i: self._update_estimate())
        grid.addWidget(self.codec_combo, 0, 3)
        grid.addWidget(self._dim("音轨"), 1, 0)
        self.audio_combo = QComboBox()
        self.audio_combo.setMinimumWidth(140)
        self.audio_combo.currentIndexChanged.connect(lambda _i: self._update_estimate())
        grid.addWidget(self.audio_combo, 1, 1)
        self.est_label = QLabel("—")
        self.est_label.setObjectName("estLabel")
        grid.addWidget(self.est_label, 1, 2, 1, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        sl.addLayout(grid)

        for combo, text in (
            (self.quality_combo, "待解析"),
            (self.codec_combo, "自动（H.264 优先）"),
            (self.audio_combo, "待解析"),
        ):
            combo.addItem(text, None)
            combo.setEnabled(False)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self.dir_edit = QLineEdit(str(core.DEFAULT_DOWNLOAD_DIR))
        dir_row.addWidget(self.dir_edit, 1)
        browse = QPushButton("浏览")
        browse.setFixedWidth(64)
        browse.clicked.connect(self._choose_dir)
        dir_row.addWidget(browse)
        open_dir = QPushButton("打开")
        open_dir.setFixedWidth(64)
        open_dir.clicked.connect(self._open_dir)
        dir_row.addWidget(open_dir)
        sl.addLayout(dir_row)

        self.add_btn = QPushButton("加入下载队列")
        self.add_btn.setObjectName("primary")
        self.add_btn.setMinimumHeight(40)
        self.add_btn.clicked.connect(self.enqueue)
        self.add_btn.setEnabled(False)
        sl.addWidget(self.add_btn)
        column.addWidget(settings_card)

        # ---------------- 下载队列 ----------------
        queue_card, ql = card()
        head = QHBoxLayout()
        queue_title = QLabel("下载队列")
        queue_title.setObjectName("cardTitle")
        head.addWidget(queue_title)
        head.addStretch(1)
        self.clear_btn = QPushButton("清空已完成")
        self.clear_btn.setFixedHeight(26)
        self.clear_btn.clicked.connect(self._clear_finished)
        head.addWidget(self.clear_btn)
        ql.addLayout(head)

        self.queue_list = QListWidget()
        self.queue_list.setMinimumHeight(120)
        self.queue_list.itemDoubleClicked.connect(self._preview_task)
        self.queue_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_list.customContextMenuRequested.connect(self._queue_menu)
        ql.addWidget(self.queue_list, 1)

        prog_row = QHBoxLayout()
        prog_row.setSpacing(10)
        self.prog_title = QLabel("空闲")
        self.prog_title.setObjectName("muted")
        prog_row.addWidget(self.prog_title, 1)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setFixedWidth(64)
        self.cancel_btn.setFixedHeight(26)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_current)
        prog_row.addWidget(self.cancel_btn)
        ql.addLayout(prog_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        ql.addWidget(self.progress)
        column.addWidget(queue_card, 3)

        # ---------------- 日志 ----------------
        log_card, lg = card("运行日志")
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(110)
        self.log_view.setStyleSheet("font-family: Consolas, 'Cascadia Mono', monospace; font-size: 12px;")
        lg.addWidget(self.log_view)
        column.addWidget(log_card, 2)
        return column

    @staticmethod
    def _dim(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        return label

    # -------------------------------------------------------------- 设置/状态
    def _load_settings(self) -> None:
        from PySide6.QtCore import QSettings

        settings = QSettings("BiliMusicDownloader", "BiliMusicDownloader")
        outdir = settings.value("outdir", str(core.DEFAULT_DOWNLOAD_DIR), type=str)
        mode = settings.value("mode", MODE_VIDEO, type=str)
        self.dir_edit.setText(outdir or str(core.DEFAULT_DOWNLOAD_DIR))
        self._last_dir = self.dir_edit.text()
        self.set_mode(mode if mode in (MODE_VIDEO, MODE_AUDIO, MODE_MP3) else MODE_VIDEO)

    def _save_settings(self) -> None:
        from PySide6.QtCore import QSettings

        settings = QSettings("BiliMusicDownloader", "BiliMusicDownloader")
        settings.setValue("outdir", self.dir_edit.text().strip())
        settings.setValue("mode", self.mode)

    def _log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{stamp}] {message}")

    def _set_hint(self, text: str, kind: str = "hint") -> None:
        self.hint_label.setObjectName(kind)
        self.hint_label.setText(text)
        self.hint_label.style().unpolish(self.hint_label)
        self.hint_label.style().polish(self.hint_label)

    def _refresh_ffmpeg_chip(self) -> None:
        self.ffmpeg_dir = core.find_ffmpeg()
        if self.ffmpeg_dir:
            self.ffmpeg_chip.setText("ffmpeg 就绪")
            self.ffmpeg_chip.setObjectName("")
            self.status_left.setText(f"ffmpeg：{self.ffmpeg_dir}")
        else:
            self.ffmpeg_chip.setText("缺少 ffmpeg · 点击安装")
            self.ffmpeg_chip.setObjectName("warn")
            self.status_left.setText("ffmpeg 未安装：视频合并与 MP3 转码不可用")
        self.ffmpeg_chip.style().unpolish(self.ffmpeg_chip)
        self.ffmpeg_chip.style().polish(self.ffmpeg_chip)

    def _refresh_account_chip(self) -> None:
        if self.account.logged_in:
            self.account_chip.setText("已登录")
            self._load_profile_async()
        else:
            self.account_chip.setText("未登录 · 仅低清晰度")
            self.status_right.setText("yt-dlp " + (core.yt_dlp.version.__version__ if core.yt_dlp else "缺失"))

    def _load_profile_async(self) -> None:
        self.profile_worker = ProfileWorker(self.account)
        self.profile_worker.done.connect(self._on_profile)
        self.profile_worker.start()

    def _on_profile(self, profile: Optional[dict]) -> None:
        if profile:
            vip = " · 大会员" if profile.get("vip") else ""
            self.account_chip.setText(f"{profile['uname']}{vip}")
            self._log(f"账号：{profile['uname']}（Lv{profile.get('level', 0)}）{vip}")
        else:
            self.account_chip.setText("登录已失效 · 点击重登")
        self.status_right.setText("yt-dlp " + (core.yt_dlp.version.__version__ if core.yt_dlp else "缺失"))

    # -------------------------------------------------------------- 解析
    def paste_from_clipboard(self) -> None:
        text = QApplication.clipboard().text()
        if not text:
            self._set_hint("剪贴板里没有内容", "hintError")
            return
        self.url_edit.setText(text.strip())
        self.start_parse()

    def start_parse(self) -> None:
        text = self.url_edit.text().strip()
        if not text:
            self._set_hint("请先粘贴 B 站链接", "hintError")
            return
        if self.parse_worker is not None and self.parse_worker.isRunning():
            return
        self.parse_btn.setEnabled(False)
        self.parse_btn.setText("解析中…")
        self._set_hint("正在解析…", "hint")
        self.parse_worker = ParseWorker(text, self.account)
        self.parse_worker.ok.connect(self._on_parsed)
        self.parse_worker.failed.connect(self._on_parse_failed)
        self.parse_worker.start()

    def _on_parse_failed(self, message: str) -> None:
        self.parse_btn.setEnabled(True)
        self.parse_btn.setText("解析链接")
        self._set_hint(message, "hintError")
        self._log(f"解析失败：{message}")
        self.add_btn.setEnabled(False)

    def _on_parsed(self, info: VideoInfo) -> None:
        self.info = info
        self.parse_btn.setEnabled(True)
        self.parse_btn.setText("重新解析")
        self._close_preview()
        self.preview_btn.setEnabled(MEDIA_AVAILABLE)
        self.preview_btn.setText("▶ 小窗预览")
        pages = len(info.pages)
        if info.kind == "favlist":
            tip = f"收藏夹解析成功 · {pages} 个视频，可勾选后批量下载"
        elif pages > 1:
            tip = f"解析成功 · 共 {pages} 个分 P"
        else:
            tip = "解析成功"
        self._set_hint(tip, "hintOk")
        self._log(f"解析成功：{info.title}（{pages} P）")

        self.title_label.setText(info.title)
        meta = " · ".join(
            part
            for part in (
                info.uploader or "未知 UP 主",
                format_duration(info.duration),
                info.bvid,
                f"{pages} P" if pages > 1 else "",
            )
            if part
        )
        self.meta_label.setText(meta)

        desc = " ".join((info.desc or "").split())
        if desc and desc != "-":
            self.desc_label.setText(desc[:160] + ("…" if len(desc) > 160 else ""))
            self.desc_label.setVisible(True)
        else:
            self.desc_label.setVisible(False)

        self.page_combo.blockSignals(True)
        self.page_combo.clear()
        for page in info.pages:
            label = f"P{page.index} · {page.title}（{format_duration(page.duration)}）"
            self.page_combo.addItem(label, page.index)
        self.page_combo.setCurrentIndex(0)
        self.page_combo.blockSignals(False)

        is_fav = info.kind == "favlist"
        self.page_row.setVisible(pages > 1 and not is_fav)
        self.all_pages_check.setVisible(pages > 1 and not is_fav)
        self.all_pages_check.setChecked(False)
        self.page_combo.setEnabled(True)

        self.fav_list.blockSignals(True)
        self.fav_list.clear()
        if is_fav:
            for page in info.pages:
                item = QListWidgetItem(
                    f"P{page.index} · {page.title}（{format_duration(page.duration)}）"
                )
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
                item.setData(Qt.ItemDataRole.UserRole, page)
                self.fav_list.addItem(item)
        self.fav_list.blockSignals(False)
        self.fav_panel.setVisible(is_fav)
        self.preview_tip.setVisible(not is_fav)
        self.tip_block.setVisible(not is_fav)
        self._update_fav_title()

        if info.cover:
            self.cover.set_placeholder("封面加载中…")
            self.cover_worker = CoverWorker(info.cover)
            self.cover_worker.done.connect(self.cover.set_image)
            self.cover_worker.start()
            QTimer.singleShot(9000, self._cover_timeout)
        else:
            self.cover.set_placeholder("无封面")

        self._refresh_quality_combos()
        self.add_btn.setEnabled(True)

    def current_page(self) -> Optional[Page]:
        if not self.info:
            return None
        if not self.page_row.isVisible():
            return self.info.pages[0]
        index = self.page_combo.currentData()
        if index in (0, None):
            return self.info.pages[0]
        for page in self.info.pages:
            if page.index == index:
                return page
        return self.info.pages[0]

    def _on_page_changed(self, _index: int) -> None:
        self._refresh_quality_combos()

    def _cover_timeout(self) -> None:
        if self.cover._pixmap is None:  # noqa: SLF001
            self.cover.set_placeholder("封面加载失败")

    def _refresh_quality_combos(self) -> None:
        page = self.current_page()
        if page is None:
            self._sync_option_state()
            return
        self.quality_combo.blockSignals(True)
        self.quality_combo.clear()
        if page:
            heights: list[tuple[int, float]] = []
            for stream in page.videos:
                key = (stream.height, stream.fps)
                if key not in heights:
                    heights.append(key)
            heights.sort(key=lambda item: (item[0], item[1]), reverse=True)
            for height, fps in heights:
                text = f"{height}P" + (f" {int(fps)}fps" if fps >= 50 else "")
                self.quality_combo.addItem(text, height)
        self.quality_combo.blockSignals(False)

        self.audio_combo.blockSignals(True)
        self.audio_combo.clear()
        if page:
            for stream in page.audios:
                self.audio_combo.addItem(stream.label, stream.fmt_id)
            if not page.audios:
                self.audio_combo.addItem("无独立音轨", None)
        self.audio_combo.blockSignals(False)
        self._refresh_codec_combo()
        self._sync_option_state()
        self._update_summary()

    def _update_summary(self) -> None:
        page = self.current_page()
        if page is None:
            self.summary_label.setText("")
            return
        heights: list[str] = []
        for stream in page.videos:
            text = f"{stream.height}P" + (f"{int(stream.fps)}" if stream.fps >= 50 else "")
            if text not in heights:
                heights.append(text)
        codecs: list[str] = []
        for stream in page.videos:
            if stream.codec not in codecs:
                codecs.append(stream.codec)
        codecs.sort(key=lambda name: CODEC_ORDER.get(name, 9))
        lines = []
        if heights:
            lines.append("清晰度 " + " / ".join(heights))
        audio_text = f"音轨 {len(page.audios)} 条" if page.audios else "无独立音轨"
        if codecs:
            audio_text += " · 编码 " + " / ".join(codecs)
        lines.append(audio_text)
        self.summary_label.setText("\n".join(lines))

    def _sync_option_state(self) -> None:
        has_info = self.info is not None
        self.quality_combo.setEnabled(has_info and self.mode == MODE_VIDEO)
        self.codec_combo.setEnabled(has_info and self.mode == MODE_VIDEO)
        self.audio_combo.setEnabled(has_info)
        self.add_btn.setEnabled(has_info and self.current_page() is not None)

    def _refresh_codec_combo(self) -> None:
        page = self.current_page()
        height = self.quality_combo.currentData()
        self.codec_combo.blockSignals(True)
        self.codec_combo.clear()
        self.codec_combo.addItem("自动（H.264 优先）", None)
        if page:
            codecs: list[str] = []
            for stream in page.videos:
                if stream.height == height and stream.codec not in codecs:
                    codecs.append(stream.codec)
            codecs.sort(key=lambda name: CODEC_ORDER.get(name, 9))
            for name in codecs:
                self.codec_combo.addItem(name, name)
        self.codec_combo.blockSignals(False)
        self._update_estimate()

    def _on_quality_changed(self, _index: int) -> None:
        self._refresh_codec_combo()

    def _pick_video(self, page: Page) -> Optional[Stream]:
        height = self.quality_combo.currentData()
        codec = self.codec_combo.currentData()
        candidates = [s for s in page.videos if s.height == height]
        if not candidates:
            candidates = page.videos
        if codec:
            filtered = [s for s in candidates if s.codec == codec]
            candidates = filtered or candidates
        if not candidates:
            return None
        return sorted(
            candidates,
            key=lambda s: (CODEC_ORDER.get(s.codec, 9), not s.has_audio, -s.tbr),
        )[0]

    def _pick_audio(self, page: Page) -> Optional[Stream]:
        fmt_id = self.audio_combo.currentData()
        for stream in page.audios:
            if stream.fmt_id == fmt_id:
                return stream
        return page.audios[0] if page.audios else None

    def _update_estimate(self) -> None:
        page = self.current_page()
        if not page:
            self.est_label.setText("—")
            return
        audio = self._pick_audio(page)
        if self.mode == MODE_VIDEO:
            video = self._pick_video(page)
            if not video:
                self.est_label.setText("—")
                return
            size = video.filesize + (0 if video.has_audio else (audio.filesize if audio else 0))
            text = f"预计 {format_size(size)}" if size else "大小未知"
            self.est_label.setText(f"{text} · {video.label}")
        else:
            size = audio.filesize if audio else 0
            ext = "MP3 320k" if self.mode == MODE_MP3 else "M4A 原音质"
            self.est_label.setText(f"预计 {format_size(size)} · {ext}")

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        for name, btn in (
            (MODE_VIDEO, self.mode_btn_video),
            (MODE_AUDIO, self.mode_btn_audio),
            (MODE_MP3, self.mode_btn_mp3),
        ):
            btn.setChecked(name == mode)
        self._sync_option_state()
        self._update_estimate()

    # -------------------------------------------------------------- 下载
    def _on_all_pages_toggled(self, checked: bool) -> None:
        self.page_combo.setEnabled(not checked)

    def _set_fav_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.fav_list.count()):
            self.fav_list.item(i).setCheckState(state)

    def _update_fav_title(self) -> None:
        total = self.fav_list.count()
        picked = sum(
            1 for i in range(total) if self.fav_list.item(i).checkState() == Qt.CheckState.Checked
        )
        self.fav_title.setText(f"收藏夹 · 已选 {picked}/{total}")

    def _selected_fav_pages(self) -> list[Page]:
        pages = []
        for i in range(self.fav_list.count()):
            item = self.fav_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                page = item.data(Qt.ItemDataRole.UserRole)
                if page is not None:
                    pages.append(page)
        return pages

    def enqueue(self) -> None:
        page = self.current_page()
        if not self.info or not page:
            self._set_hint("请先解析链接", "hintError")
            return
        outdir = Path(self.dir_edit.text().strip() or str(core.DEFAULT_DOWNLOAD_DIR))
        try:
            outdir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._set_hint(f"目录不可用：{exc}", "hintError")
            return
        if self.mode in (MODE_VIDEO, MODE_MP3) and not self.ffmpeg_dir:
            self._set_hint("缺少 ffmpeg：视频需要合并音轨，MP3 需要转码。请先点击右上角安装", "hintError")
            return

        if self.info.kind == "favlist":
            targets = self._selected_fav_pages()
            if not targets:
                self._set_hint("请先在收藏夹列表里勾选要下载的视频", "hintError")
                return
            batch = True
        elif self.page_row.isVisible() and self.all_pages_check.isChecked():
            targets = self.info.pages
            batch = True
        else:
            targets = [page]
            batch = False
        if len(self.info.pages) == 1 and not self.info.pages[0].audios and self.mode != MODE_VIDEO:
            self._set_hint("这个视频没有独立音轨，无法单独下载音频", "hintError")
            return

        added = 0
        for target in targets:
            spec, mode_text = self._make_spec(target, outdir)
            if spec is None:
                continue
            item = QListWidgetItem()
            self.queue_list.addItem(item)
            task = QueuedTask(spec=spec, item=item, mode_text=mode_text)
            self.tasks.append(task)
            self._render_task(task)
            self._log(f"加入队列：{spec.title}（{mode_text}）")
            added += 1
        if not added:
            self._set_hint("没有可下载的内容", "hintError")
            return
        if batch:
            word = "视频" if self.info.kind == "favlist" else "分 P"
            self._log(f"已批量加入 {added} 个{word}")
        self._save_settings()
        self._start_next()

    def _make_spec(self, page: Page, outdir: Path) -> tuple[Optional[DownloadSpec], str]:
        video = self._pick_video(page) if self.mode == MODE_VIDEO else None
        audio = self._pick_audio(page)
        if self.mode == MODE_VIDEO and video is None:
            self._log(f"跳过 P{page.index}：没有可用的视频流")
            return None, ""
        multi = bool(self.info and len(self.info.pages) > 1)
        if self.info and self.info.kind == "favlist":
            title = page.title or f"P{page.index}"
            if any(p.title == page.title and p.index != page.index for p in self.info.pages):
                title = f"{title} P{page.index}"
        elif self.info and multi:
            title = f"{self.info.title} P{page.index}"
        else:
            title = self.info.title if self.info else page.title
        spec = DownloadSpec(
            title=title,
            url=page.url,
            outdir=outdir,
            mode=self.mode,
            video_id=video.fmt_id if video else "",
            audio_id=audio.fmt_id if audio else "",
            account=self.account,
            page_label=f"P{page.index} {page.title}" if multi else "",
        )
        mode_text = {MODE_VIDEO: "视频", MODE_AUDIO: "音频", MODE_MP3: "MP3"}[self.mode]
        if self.mode == MODE_VIDEO and video:
            mode_text = f"视频 {video.label}"
        elif audio:
            mode_text = f"{mode_text} {audio.label}"
        return spec, mode_text

    def _render_task(self, task: QueuedTask) -> None:
        icon = {"waiting": "等待", "running": "下载中", "done": "完成", "failed": "失败", "canceled": "取消"}
        status = icon.get(task.status, task.status)
        if task.status == "running":
            status = f"{int(task.progress * 100)}%"
        name = task.spec.title
        if len(name) > 42:
            name = name[:42] + "…"
        task.item.setText(f"[{status}]  {name}    · {task.mode_text}")
        if task.status == "done":
            task.item.setForeground(QColor("#4ecb8f"))
        elif task.status == "failed":
            task.item.setForeground(QColor("#ff6b81"))
        elif task.status == "running":
            task.item.setForeground(QColor("#fb7299"))
        else:
            task.item.setForeground(QColor("#d6dae8"))
        task.item.setToolTip(str(task.path) if task.path else task.spec.url)

    def _waiting_tasks(self) -> list[QueuedTask]:
        return [task for task in self.tasks if task.status == "waiting"]

    def _start_next(self) -> None:
        if self.worker is not None:
            return
        pending = self._waiting_tasks()
        if not pending:
            self.prog_title.setText("空闲")
            self.cancel_btn.setEnabled(False)
            return
        task = pending[0]
        task.status = "running"
        task.progress = 0.0
        self._render_task(task)
        self.progress.setValue(0)
        self.prog_title.setText(f"正在处理：{task.spec.title[:40]}")
        self.cancel_btn.setEnabled(True)
        self.worker = DownloadWorker(task.spec)
        self.worker.progress.connect(lambda data, t=task: self._on_progress(t, data))
        self.worker.log.connect(self._log)
        self.worker.ok.connect(lambda path, t=task: self._on_task_done(t, path))
        self.worker.failed.connect(lambda msg, t=task: self._on_task_failed(t, msg))
        self.worker.start()

    def _on_progress(self, task: QueuedTask, data: dict) -> None:
        task.progress = float(data.get("pct") or 0)
        self.progress.setValue(int(task.progress * 1000))
        speed = data.get("speed") or 0
        eta = data.get("eta") or 0
        parts = [data.get("stage") or "下载中"]
        if speed:
            parts.append(f"{format_size(speed)}/s")
        if eta:
            parts.append(f"剩余 {format_duration(eta)}")
        self.prog_title.setText(" · ".join(parts))
        self._render_task(task)

    def _on_task_done(self, task: QueuedTask, path: str) -> None:
        task.status = "done"
        task.progress = 1.0
        task.path = path
        self._render_task(task)
        self.progress.setValue(1000)
        self._log(f"完成：{path}")
        self.prog_title.setText(f"完成：{Path(path).name if path else task.spec.title}")
        self._finish_worker()

    def _on_task_failed(self, task: QueuedTask, message: str) -> None:
        task.status = "failed" if message != "已取消" else "canceled"
        self._render_task(task)
        self.prog_title.setText(f"失败：{message[:60]}")
        self._log(f"失败：{message}")
        self._finish_worker()

    def _finish_worker(self) -> None:
        if self.worker is not None:
            self.worker.wait(500)
            self.worker = None
        self.cancel_btn.setEnabled(False)
        QTimer.singleShot(300, self._start_next)

    def _cancel_current(self) -> None:
        if self.worker is None:
            return
        self.worker.cancel()
        self.cancel_btn.setEnabled(False)
        self.prog_title.setText("正在取消…")
        self._log("用户取消当前下载")

    def _clear_finished(self) -> None:
        keep: list[QueuedTask] = []
        for task in self.tasks:
            if task.status in ("done", "failed", "canceled"):
                self.queue_list.takeItem(self.queue_list.row(task.item))
            else:
                keep.append(task)
        self.tasks = keep

    def _open_task_file(self, item: QListWidgetItem) -> None:
        for task in self.tasks:
            if task.item is item and task.path and Path(task.path).exists():
                self._reveal(Path(task.path))
                return

    @staticmethod
    def _reveal(path: Path) -> None:
        try:
            if sys.platform == "win32":
                os.startfile(str(path))  # noqa: S606
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
        except OSError:
            pass

    # ---------------------------------------------------------- 小窗预览
    def start_preview(self) -> None:
        if not MEDIA_AVAILABLE or self.preview is None:
            self._set_hint("预览需要 PySide6-Addons：pip install PySide6-Addons", "err")
            return
        if self.media_stack.currentIndex() == 1 and self.preview.is_playing():
            self.preview.toggle()
            return
        if self.preview_worker is not None and self.preview_worker.isRunning():
            return
        page = self.current_page()
        if self.info is None or page is None:
            self._set_hint("请先解析链接", "err")
            return
        if not self.ffmpeg_dir:
            self._set_hint("预览需要 ffmpeg 合并音视频，请先点右上角安装", "err")
            return
        self.preview_btn.setEnabled(False)
        self.preview_btn.setText("准备预览…")
        self._set_hint("正在准备预览片源（取最低清晰度）…", "hint")
        self.preview_worker = PreviewWorker(self.info, page, self.account)
        self.preview_worker.progress.connect(self._on_preview_progress)
        self.preview_worker.done.connect(self._on_preview_ready)
        self.preview_worker.failed.connect(self._on_preview_failed)
        self.preview_worker.start()
        self._log(f"准备预览：{self.info.bvid} P{page.index}（最低清晰度）")

    def _on_preview_progress(self, data: dict) -> None:
        pct = int(float(data.get("pct") or 0) * 100)
        self.preview_btn.setText(f"准备 {pct}%")

    def _on_preview_ready(self, path: str) -> None:
        self.preview_btn.setEnabled(True)
        self.preview_btn.setText("▶ 小窗预览")
        if self.preview is None:
            return
        self.media_stack.setCurrentIndex(1)
        self.preview.play_file(path)
        self.preview_btn.setText("❚❚ 暂停预览")
        self._set_hint("小窗预览中，点 ✕ 收起", "hintOk")
        self._log(f"预览就绪：{Path(path).name}")

    def _on_preview_failed(self, message: str) -> None:
        self.preview_btn.setEnabled(True)
        self.preview_btn.setText("▶ 小窗预览")
        self._set_hint(message, "err")
        self._log(f"预览失败：{message}")

    def _sync_preview_btn(self, state) -> None:
        if getattr(self.preview, "isHidden", lambda: True)() or self.media_stack.currentIndex() != 1:
            return
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.preview_btn.setText("❚❚ 暂停预览" if playing else "▶ 继续预览")

    def _close_preview(self) -> None:
        if self.preview is not None:
            self.preview.player.stop()
            self.preview.player.setSource(QUrl())
        if hasattr(self, "media_stack"):
            self.media_stack.setCurrentIndex(0)
        if hasattr(self, "preview_btn"):
            self.preview_btn.setText("▶ 小窗预览")

    def _preview_task(self, item: QListWidgetItem) -> None:
        for task in self.tasks:
            if task.item is item:
                path = Path(task.path) if task.path else None
                if path is None or not path.exists():
                    self._set_hint("这个任务还没有可播放的文件", "err")
                    return
                if MEDIA_AVAILABLE and self.preview is not None:
                    self.media_stack.setCurrentIndex(1)
                    self.preview.play_file(str(path))
                    self._set_hint(f"正在预览：{path.name}", "hintOk")
                else:
                    self._reveal(path)
                return

    def _reveal_task(self, item: QListWidgetItem) -> None:
        for task in self.tasks:
            if task.item is item and task.path and Path(task.path).exists():
                self._reveal(Path(task.path).parent)
                return

    def _queue_menu(self, pos) -> None:
        item = self.queue_list.itemAt(pos)
        if item is None:
            return
        menu = QMenu(self)
        menu.addAction("小窗预览", lambda: self._preview_task(item))
        menu.addAction("用默认播放器打开", lambda: self._open_task_file(item))
        menu.addAction("在文件夹中显示", lambda: self._reveal_task(item))
        menu.exec(self.queue_list.mapToGlobal(pos))

    # -------------------------------------------------------------- 其它操作
    def _choose_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择下载目录", self.dir_edit.text())
        if folder:
            self.dir_edit.setText(folder)
            self._save_settings()

    def _open_dir(self) -> None:
        folder = Path(self.dir_edit.text().strip() or str(core.DEFAULT_DOWNLOAD_DIR))
        folder.mkdir(parents=True, exist_ok=True)
        self._reveal(folder)

    def _open_login(self) -> None:
        dialog = LoginDialog(self.account, self)
        dialog.exec()
        self._refresh_account_chip()
        if self.info and self.url_edit.text().strip():
            self._log("账号状态已变更，自动重新解析以刷新清晰度")
            self._set_hint("账号状态已更新，正在刷新清晰度…", "hint")
            self.start_parse()

    def _on_ffmpeg_chip(self) -> None:
        if self.ffmpeg_dir:
            self._log(f"ffmpeg 位置：{self.ffmpeg_dir}")
            return
        from PySide6.QtWidgets import QMessageBox

        answer = QMessageBox.question(
            self,
            "安装 ffmpeg",
            "视频下载需要 ffmpeg 合并音视频，MP3 也需要它转码。\n"
            "是否自动下载官方静态编译版（约 100 MB）？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.ffmpeg_chip.setEnabled(False)
        self.ffmpeg_chip.setText("下载中 0%")
        self.ffmpeg_worker = FfmpegWorker()
        self.ffmpeg_worker.progress.connect(self._on_ffmpeg_progress)
        self.ffmpeg_worker.ok.connect(self._on_ffmpeg_ok)
        self.ffmpeg_worker.failed.connect(self._on_ffmpeg_failed)
        self.ffmpeg_worker.start()

    def _on_ffmpeg_progress(self, pct: float, message: str) -> None:
        self.ffmpeg_chip.setText(f"下载中 {int(pct * 100)}%")
        self.status_left.setText(message)

    def _on_ffmpeg_ok(self, path: str) -> None:
        self.ffmpeg_chip.setEnabled(True)
        self._log(f"ffmpeg 安装完成：{path}")
        self._refresh_ffmpeg_chip()

    def _on_ffmpeg_failed(self, message: str) -> None:
        self.ffmpeg_chip.setEnabled(True)
        self.ffmpeg_chip.setText("安装失败 · 重试")
        self._log(message)

    # -------------------------------------------------------------- 拖拽
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        text = ""
        if event.mimeData().hasUrls():
            text = event.mimeData().urls()[0].toString()
        elif event.mimeData().hasText():
            text = event.mimeData().text()
        if text:
            self.url_edit.setText(text.strip())
            self.start_parse()
            event.acceptProposedAction()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_settings()
        self._close_preview()
        if self.worker is not None:
            self.worker.cancel()
            self.worker.wait(1500)
        if self.preview_worker is not None and self.preview_worker.isRunning():
            self.preview_worker.wait(1500)
        super().closeEvent(event)


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("B 站音视频下载器")
    app.setStyle("Fusion")
    font = QFont("Microsoft YaHei UI", 10)
    app.setFont(font)
    window = MainWindow()
    window.show()
    return app.exec()
