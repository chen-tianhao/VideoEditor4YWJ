"""VideoEditor4YWJ —— 调 ffmpeg 的简易视频编辑器。

启动：python main.py
也可带文件参数：python main.py "D:\\video\\a.mp4"
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from ui import theme
from ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("VideoEditor4YWJ")
    app.setApplicationDisplayName("视频编辑器")
    theme.apply(app)

    window = MainWindow()
    window.show()
    app.setWindowIcon(window.windowIcon())

    if len(sys.argv) > 1:
        candidates = [Path(p) for p in sys.argv[1:] if Path(p).is_file()]
        if candidates:
            window.load_files(candidates)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
