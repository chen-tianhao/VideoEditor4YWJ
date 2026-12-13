"""端到端：通过界面触发真实 ffmpeg 任务（单文件 + 批量），检查产物。"""

from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import ffmpeg  # noqa: E402
from ui import theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

SAMPLE = ROOT / ".runtime" / "sample.mp4"
OUT = ROOT / ".runtime" / "out"


def wait_job(window: MainWindow, app: QApplication, seconds: float = 60.0) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        if window.job is None:
            return True
        time.sleep(0.03)
    return False


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    second = OUT / "second.mp4"
    if not second.exists():
        shutil.copy(SAMPLE, second)

    app = QApplication(sys.argv)
    theme.apply(app)
    window = MainWindow()
    window.show()

    failures: list[str] = []

    # ---------- 单文件：截取 1s~3s ----------
    single = OUT / "ui_single.mp4"
    single.unlink(missing_ok=True)
    window.load_files([SAMPLE])
    window.trim_bar.set_values(1.0, 3.0, notify=True)
    app.processEvents()
    window.out_edit.setText(str(single))
    window._out_touched = True
    window.start_job()
    if not wait_job(window, app):
        failures.append("单文件任务超时")
    elif not single.exists():
        failures.append("单文件未产出成品")
    else:
        info = ffmpeg.probe(window.ffprobe_path, single)
        print(f"单文件 -> {single.name}  {info.duration:.2f}s  {info.width}x{info.height}")
        if not (1.5 < info.duration < 3.5):
            failures.append(f"单文件时长异常 {info.duration:.2f}")

    # ---------- 批量：两个文件同样参数 ----------
    window.load_files([SAMPLE, second])
    window.chip_group.button(1).click()  # 仅视频
    app.processEvents()
    window.out_edit.setText(str(OUT / "batch_target.mp4"))
    window._out_touched = True
    window.start_job()
    if not wait_job(window, app, 90.0):
        failures.append("批量任务超时")
    produced = sorted(p.name for p in OUT.glob("sample_video*.mp4")) + sorted(
        p.name for p in OUT.glob("second_video*.mp4")
    )
    print("批量产出：", produced)
    if not any(n.startswith("sample_video") for n in produced):
        failures.append("批量缺 sample 产物")
    if not any(n.startswith("second_video") for n in produced):
        failures.append("批量缺 second 产物")

    if failures:
        print("\n失败：")
        for item in failures:
            print("  -", item)
        return 1
    print("\n端到端通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
