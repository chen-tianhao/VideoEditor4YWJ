"""离屏渲染界面截图，用于人工核对布局。

运行：python tests/shot.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

SAMPLE = ROOT / ".runtime" / "sample.mp4"
OUT = ROOT / ".runtime"


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main() -> int:
    app = QApplication(sys.argv)
    theme.apply(app)
    window = MainWindow()
    window.resize(1120, 830)
    window.show()
    window.load_files([SAMPLE])
    wait(1400)

    names = ["trim", "video", "audio", "speed", "crop"]
    for index, name in enumerate(names):
        window.chip_group.button(index).click()
        wait(700)
        path = OUT / f"shot_{index}_{name}.png"
        window.grab().save(str(path))
        print(path)

    window.chip_group.button(0).click()
    wait(200)
    window.btn_log.click()
    wait(300)
    window.grab().save(str(OUT / "shot_5_log.png"))
    print(OUT / "shot_5_log.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
