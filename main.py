"""启动入口：双击 run.bat 或 python main.py 运行界面。

带 --selftest 参数时不开界面，只做一次自检（导入依赖、解析一个视频、检查 ffmpeg 与目录），
把结果写到 exe/脚本同目录的 selftest.log。用于验证打包出来的可执行文件是否完整。
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def selftest() -> int:
    """无界面自检：返回 0 表示一切正常。"""
    lines: list[str] = []
    ok = True

    def note(text: str) -> None:
        lines.append(text)

    try:
        note(f"python {sys.version.split()[0]}  frozen={getattr(sys, 'frozen', False)}")
        import PySide6

        note(f"PySide6 {PySide6.__version__}")
        import yt_dlp

        note(f"yt-dlp {yt_dlp.version.__version__}")
        import requests

        note(f"requests {requests.__version__}")
    except Exception as exc:  # noqa: BLE001
        note(f"[FAIL] 依赖导入失败：{exc}")
        ok = False

    try:
        import bili_core as core

        note(f"ROOT_DIR {core.ROOT_DIR}")
        note(f"DOWNLOAD_DIR {core.DEFAULT_DOWNLOAD_DIR}")
        note(f"ffmpeg {core.find_ffmpeg()}")
        info = core.probe("https://www.bilibili.com/video/BV1GJ411x7h7")
        note(f"解析成功：{info.title} / {len(info.pages)} P / 清晰度 {len(info.pages[0].videos)} 档")
        note(f"音轨 {[a.label for a in info.pages[0].audios]}")
    except Exception as exc:  # noqa: BLE001
        note(f"[FAIL] 解析失败：{exc}")
        note(traceback.format_exc())
        ok = False

    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        note(f"Qt 平台插件：{app.platformName()}")
    except Exception as exc:  # noqa: BLE001
        note(f"[FAIL] Qt 初始化失败：{exc}")
        ok = False

    note("SELFTEST " + ("OK" if ok else "FAILED"))
    target = _app_dir() / "selftest.log"
    target.write_text("\n".join(lines) + "\n", "utf-8")
    return 0 if ok else 1


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()

    try:
        import PySide6  # noqa: F401
    except ImportError:
        print("缺少依赖，请先运行 setup.bat 安装（或执行：pip install -r requirements.txt）")
        return 1

    import bili_ui

    return bili_ui.run()


if __name__ == "__main__":
    sys.exit(main())
