"""把上级目录的 bili_core.py 同步到 mobile/，供打包使用。

手机上 bili_core.py 必须和 main.py 在同一个源码目录里（APK 内），
桌面调试时 main.py 会优先用上级目录那份，所以这里只是复制一份，
保证两边逻辑完全一致（改代码只改根目录那份，然后跑一次本脚本）。

用法：python mobile/sync_core.py
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "bili_core.py"
DST = HERE / "bili_core.py"

HEADER = (
    "# B 站音视频下载核心逻辑（由 mobile/sync_core.py 从项目根目录 bili_core.py 自动复制，请勿直接修改）\n"
    "# 修改请改根目录那份，然后执行：python mobile/sync_core.py\n"
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def main() -> int:
    if not SRC.exists():
        print(f"找不到源文件：{SRC}")
        return 1
    text = SRC.read_text("utf-8")
    DST.write_text(HEADER + text, "utf-8")
    print(f"已同步：{SRC.name} -> {DST}（sha256 {digest(DST)}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
