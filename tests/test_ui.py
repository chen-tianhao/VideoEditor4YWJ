"""界面冒烟测试：离屏构建主窗口、载入样本、检查状态，不发真实任务。

运行：python tests/test_ui.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core import ffmpeg  # noqa: E402
from ui import theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

SAMPLE = ROOT / ".runtime" / "sample.mp4"


def main() -> int:
    if not SAMPLE.exists():
        print("缺少样本，请先运行 tests/test_core.py")
        return 1

    app = QApplication(sys.argv)
    theme.apply(app)
    window = MainWindow()
    window.show()
    window.load_files([SAMPLE])

    problems: list[str] = []
    if window.info is None:
        problems.append("未探测到媒体信息")
    if not window.ffmpeg_path:
        problems.append("未定位到 ffmpeg")
    if "sample_trim" not in window.out_edit.text():
        problems.append(f"输出路径未自动生成：{window.out_edit.text()!r}")
    if window.trim_bar.values()[1] <= 0:
        problems.append("时间轴未初始化")

    command = window._preview_command()
    if not command:
        problems.append("命令预览为空")
    else:
        print("命令预览：", " ".join(command.argv))

    for index, op in enumerate(["trim", "video", "audio", "speed", "crop"]):
        window.chip_group.button(index).click()
        app.processEvents()
        if window.current_op != op:
            problems.append(f"切换操作失败：{op}")
        if not window._preview_command():
            problems.append(f"操作 {op} 无法生成命令")

    window.chip_group.button(4).click()
    app.processEvents()
    x, y, w, h = window.preview.crop_pixels()
    print(f"裁剪框：{w}×{h} @ {x},{y}")
    if w <= 0 or h <= 0:
        problems.append("裁剪区域无效")

    window.chip_group.button(0).click()
    app.processEvents()
    window.cancel_job()
    QTimer.singleShot(200, app.quit)
    app.exec()

    if problems:
        print("\n发现问题：")
        for item in problems:
            print("  -", item)
        return 1
    print("\n界面层通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
