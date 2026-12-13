"""回归测试：覆盖审查中发现并修复的缺陷，防止回退。

运行：python tests/test_regress.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from core import ffmpeg, ops  # noqa: E402
from ui import theme  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

DEMO = ROOT / ".runtime" / "demo.mp4"
TMP = ROOT / ".runtime" / "regress"
AUD = TMP / "audio.m4a"

# 模态对话框会让离屏脚本卡死，打桩成非阻塞，并记录弹窗标题
dialogs: list[str] = []
QMessageBox.critical = staticmethod(
    lambda *a, **k: dialogs.append(str(a[1]) if len(a) > 1 else "") or QMessageBox.Ok
)
QMessageBox.warning = staticmethod(
    lambda *a, **k: dialogs.append(str(a[1]) if len(a) > 1 else "") or QMessageBox.Ok
)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)


def ensure_media() -> None:
    TMP.mkdir(parents=True, exist_ok=True)
    if not DEMO.exists():
        DEMO.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-shortest", str(DEMO),
            ],
            check=True,
        )
    if not AUD.exists():
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
                "-c:a", "aac", "-b:a", "128k", str(AUD),
            ],
            check=True,
        )


def main() -> int:
    ensure_media()
    app = QApplication(sys.argv)
    theme.apply(app)
    window = MainWindow()
    window.show()
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

    def pump(seconds: float = 0.2) -> None:
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)

    def wait_job(seconds: float = 90.0) -> None:
        end = time.time() + seconds
        while window.job is not None and time.time() < end:
            pump(0.05)

    def fresh() -> None:
        for png in TMP.glob("*.mp4"):
            png.unlink(missing_ok=True)

    # ---------- A. ffprobe 缺失时的兜底 ----------
    info = ffmpeg.probe("", DEMO, window.ffmpeg_path)
    check(
        "A1 无 ffprobe 时用 ffmpeg 兜底探测",
        info.has_video and info.duration > 1 and info.width > 0,
        f"-> {info.summary}",
    )
    saved_probe = window.ffprobe_path
    window.ffprobe_path = ""
    window.load_files([DEMO])
    check(
        "A2 ffprobe_path 为空仍可载入",
        window.current == DEMO and window.info is not None,
    )
    window.ffprobe_path = saved_probe

    # ---------- B. 批量中单个文件失败不阻塞其余 ----------
    fresh()
    bad = TMP / "bad.mp4"
    good = TMP / "good.mp4"
    shutil.copy(DEMO, bad)
    shutil.copy(DEMO, good)
    window.load_files([bad, good])
    check("B0 批量载入两个文件", len(window.queue) == 2, f"-> {len(window.queue)}")
    window.out_edit.setText(str(TMP / "batch.mp4"))
    window._out_touched = True

    real_run = ffmpeg.run

    def flaky_run(argv, total, on_progress=None, on_log=None, is_cancelled=None):
        if any("bad.mp4" in str(a) for a in argv):
            return -1, ["boom: 模拟处理失败"]
        return real_run(argv, total, on_progress, on_log, is_cancelled)

    ffmpeg.run = flaky_run
    dialogs.clear()
    try:
        window.start_job()
        wait_job()
    finally:
        ffmpeg.run = real_run
    produced = sorted(p.name for p in TMP.glob("good_*.mp4"))
    check(
        "B1 失败文件不阻塞后续",
        window._succeeded == 1 and window.queue_index >= 2 and bool(produced),
        f"-> 成功 {window._succeeded}/2，产物 {produced}",
    )
    check(
        "B2 结束后只汇总弹一次",
        len([d for d in dialogs if "未处理成功" in d]) == 1,
        f"-> 弹窗 {dialogs}",
    )

    # ---------- C. 全部失败 ----------
    fresh()
    shutil.copy(DEMO, TMP / "b1.mp4")
    shutil.copy(DEMO, TMP / "b2.mp4")
    window.load_files([TMP / "b1.mp4", TMP / "b2.mp4"])
    window.out_edit.setText(str(TMP / "all.mp4"))
    window._out_touched = True

    def always_fail(argv, total, on_progress=None, on_log=None, is_cancelled=None):
        return -1, ["boom"]

    ffmpeg.run = always_fail
    dialogs.clear()
    try:
        window.start_job()
        wait_job()
    finally:
        ffmpeg.run = real_run
    check(
        "C 全部失败时状态正确且只弹一次",
        window._succeeded == 0
        and "没有文件处理成功" in window.lbl_status.text()
        and len(dialogs) == 1,
        f"-> 状态「{window.lbl_status.text()}」，弹窗 {len(dialogs)} 个",
    )

    # ---------- D. 取消批量 ----------
    fresh()
    shutil.copy(DEMO, TMP / "c1.mp4")
    shutil.copy(DEMO, TMP / "c2.mp4")
    window.load_files([TMP / "c1.mp4", TMP / "c2.mp4"])
    window.out_edit.setText(str(TMP / "cancel.mp4"))
    window._out_touched = True
    window.chip_group.button(3).click()
    window._set_speed(0.25)
    window.start_job()
    pump(1.0)
    window.cancel_job()
    wait_job()
    check(
        "D 取消后批次立即停止",
        window.job is None and window.lbl_status.text() == "已取消",
        f"-> 状态「{window.lbl_status.text()}」",
    )
    window.chip_group.button(0).click()

    # ---------- E. 绝不覆盖、绝不误删 ----------
    fresh()
    window.load_files([DEMO])
    victim = TMP / "victim.mp4"
    victim.write_bytes(b"OLD-CONTENT")
    window.out_edit.setText(str(victim))
    window._out_touched = True
    window.chip_group.button(3).click()
    window._set_speed(0.25)
    window.start_job()
    pump(1.2)
    window.cancel_job()
    wait_job()
    check(
        "E1 取消不会误删已有文件",
        victim.exists() and victim.read_bytes() == b"OLD-CONTENT",
    )
    shown = window.out_edit.text().strip()
    check(
        "E2 同名输出改写为新文件",
        shown != str(victim) and "victim_2" in shown,
        f"-> {Path(shown).name}",
    )
    window.chip_group.button(0).click()

    # ---------- F. 裁剪数值框与实际值一致 ----------
    window.load_files([DEMO])
    window.chip_group.button(4).click()
    pump(0.2)
    window.sp_w.setValue(320)
    window.sp_h.setValue(180)
    window.sp_x.setValue(9999)
    pump(0.1)
    actual = window.preview.crop_pixels()
    shown_box = (
        window.sp_x.value(),
        window.sp_y.value(),
        window.sp_w.value(),
        window.sp_h.value(),
    )
    check("F 裁剪数值框与实际值一致", shown_box == actual, f"-> {shown_box} / {actual}")

    # ---------- G. 非法时间输入 ----------
    window.load_files([DEMO])
    window.trim_bar.set_values(1.0, 3.0, notify=True)
    window.ed_start.setText("abc")
    window._apply_start_text()
    check(
        "G 非法时间输入被拒绝且不回零",
        abs(window.trim_bar.values()[0] - 1.0) < 1e-6
        and window.ed_start.text() == "00:00:01",
        f"-> {window.ed_start.text()}",
    )

    # ---------- H. 纯音频截取默认流拷贝 ----------
    ainfo = ffmpeg.probe(window.ffprobe_path, AUD, window.ffmpeg_path)
    command = ops.build(
        window.ffmpeg_path,
        AUD,
        TMP / "a.m4a",
        ops.OpParams(op="trim", start=1.0, duration=2.0),
        ainfo,
    )
    check("H 纯音频截取默认走流拷贝", not command.needs_encode, f"-> {command.note}")

    # ---------- I. 配置损坏 ----------
    window.cfg._data["window_size"] = "oops"
    try:
        window._restore_geometry()
        check("I 配置损坏不崩溃", True)
    except Exception as exc:  # noqa: BLE001
        check("I 配置损坏不崩溃", False, f"-> {exc!r}")
    window.cfg._data["window_size"] = [1100, 780]

    # ---------- J. 非媒体文件 ----------
    junk = TMP / "junk.txt"
    junk.write_text("hello", encoding="utf-8")
    before = window.current
    window.load_files([junk])
    check("J1 全部是垃圾文件时拒绝载入", window.current == before)

    window.load_files([junk, DEMO])
    check(
        "J2 排在前面的垃圾文件被剔除而不整批拒绝",
        window.current == DEMO and junk not in window.queue,
        f"-> 队列 {[p.name for p in window.queue]}",
    )

    # ---------- K. 载入后进度行重置 ----------
    check("K 载入后进度行重置", not window.progress_box.isVisible())

    failed = [name for name, ok, _ in results if not ok]
    print("=" * 56)
    print(f"通过 {len(results) - len(failed)}/{len(results)}")
    if failed:
        print("未通过：", failed)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
