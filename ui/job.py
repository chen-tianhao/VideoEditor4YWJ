"""后台线程：执行 ffmpeg 与抽帧，避免阻塞界面。"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from core import ffmpeg


class JobThread(QThread):
    """一次 ffmpeg 任务；进度与日志通过信号回到主线程。"""

    progress = Signal(float, str, float)  # 百分比, 已处理时间, 剩余秒
    log = Signal(str)
    done = Signal(int, list)  # 退出码, stderr 尾部

    def __init__(self, argv: list[str], expected_seconds: float, parent=None) -> None:
        super().__init__(parent)
        self._argv = argv
        self._expected = expected_seconds
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:  # noqa: D401
        try:
            code, err = ffmpeg.run(
                self._argv,
                self._expected,
                on_progress=lambda pct, clock, eta: self.progress.emit(pct, clock, eta),
                on_log=lambda line: self.log.emit(line),
                is_cancelled=self._cancel.is_set,
            )
        except Exception as exc:  # 线程内异常也必须回报，否则界面会一直卡在“处理中”
            self.done.emit(-1, [f"任务异常：{exc!r}"])
            return
        self.done.emit(code, err[-12:])


class FrameThread(QThread):
    """抽取单帧用于预览。"""

    ready = Signal(bool, str, float)  # 成功?, png 路径, 时间点

    def __init__(
        self, ffmpeg_path: str, media: Path, at_seconds: float, out_png: Path, parent=None
    ) -> None:
        super().__init__(parent)
        self._ffmpeg = ffmpeg_path
        self._media = media
        self._at = at_seconds
        self._out = out_png

    def run(self) -> None:  # noqa: D401
        try:
            ok = ffmpeg.extract_frame(self._ffmpeg, self._media, self._at, self._out)
        except Exception:
            ok = False
        self.ready.emit(ok, str(self._out), self._at)
