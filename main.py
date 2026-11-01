"""启动入口：双击 启动.bat 或运行 python main.py。"""

from __future__ import annotations

import sys


def main() -> int:
    try:
        import PySide6  # noqa: F401
    except ImportError:
        print("缺少依赖，请先运行 setup.bat 安装（或执行：pip install -r requirements.txt）")
        return 1

    import bili_ui

    return bili_ui.run()


if __name__ == "__main__":
    sys.exit(main())
