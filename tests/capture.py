"""在真实桌面上运行界面，逐个功能抓图并保存（不在离屏模式，字体与控件真实渲染）。

运行：QT_QPA_PLATFORM= python tests/capture.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["QT_QPA_PLATFORM"] = ""

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

DEMO = ROOT / ".runtime" / "demo.mp4"
SHOTS = ROOT / ".runtime" / "shots"


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv)
    theme.apply(app)

    window = MainWindow()
    window.resize(1120, 830)
    window.show()
    window.load_files([DEMO])
    wait(1500)

    # 1. 截取：把区间设成 2s~7s，让时间轴看得出选择范围
    window.chip_group.button(0).click()
    window.trim_bar.set_values(2.0, 7.0, notify=True)
    wait(900)
    window.grab().save(str(SHOTS / "01_trim.png"))

    # 2. 仅视频
    window.chip_group.button(1).click()
    wait(600)
    window.grab().save(str(SHOTS / "02_video_only.png"))

    # 3. 仅音频
    window.chip_group.button(2).click()
    wait(600)
    window.grab().save(str(SHOTS / "03_audio_only.png"))

    # 4. 变速：选 2×
    window.chip_group.button(3).click()
    window._set_speed(2.0)
    wait(600)
    window.grab().save(str(SHOTS / "04_speed.png"))

    # 5. 裁剪：给一个有意义的 16:9 子区域
    window.chip_group.button(4).click()
    wait(400)
    window.preview.set_crop_pixels(160, 90, 960, 540)
    window._on_crop_changed(*window.preview.crop_pixels())
    wait(500)
    window.grab().save(str(SHOTS / "05_crop.png"))

    # 6. 命令明细展开
    window.chip_group.button(0).click()
    window.trim_bar.set_values(2.0, 7.0, notify=True)
    window.btn_log.click()
    wait(600)
    window.grab().save(str(SHOTS / "06_command.png"))

    for png in sorted(SHOTS.glob("*.png")):
        print(f"{png.stat().st_size // 1024:>4} KB  {png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
