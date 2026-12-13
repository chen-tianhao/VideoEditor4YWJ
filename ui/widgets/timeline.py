"""时间轴双滑块：拖动即产出起止时间，与输入框双向联动。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from core.ffmpeg import fmt_clock
from ui import theme

HANDLE_W = 10
MIN_SPAN = 0.1


class TrimBar(QWidget):
    changed = Signal(float, float)  # start, end（单位秒）

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(48)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

        self._duration = 0.0
        self._start = 0.0
        self._end = 0.0
        self._drag: str | None = None
        self._grab_offset = 0.0

    # ---------------- 数据 ----------------
    def set_duration(self, duration: float) -> None:
        self._duration = max(0.0, float(duration))
        self._start = 0.0
        self._end = self._duration
        self.update()

    def values(self) -> tuple[float, float]:
        return self._start, self._end

    def set_values(self, start: float, end: float, notify: bool = False) -> None:
        if self._duration <= 0:
            return
        start = max(0.0, min(float(start), self._duration - MIN_SPAN))
        end = max(start + MIN_SPAN, min(float(end), self._duration))
        if abs(start - self._start) < 1e-6 and abs(end - self._end) < 1e-6:
            return
        self._start, self._end = start, end
        self.update()
        if notify:
            self.changed.emit(self._start, self._end)

    # ---------------- 几何 ----------------
    def _track_rect(self) -> QRectF:
        return QRectF(HANDLE_W, 24, max(1.0, self.width() - HANDLE_W * 2), 8)

    def _x_of(self, t: float) -> float:
        track = self._track_rect()
        if self._duration <= 0:
            return track.left()
        return track.left() + track.width() * (t / self._duration)

    def _t_of(self, x: float) -> float:
        track = self._track_rect()
        if self._duration <= 0 or track.width() <= 0:
            return 0.0
        ratio = (x - track.left()) / track.width()
        return max(0.0, min(1.0, ratio)) * self._duration

    # ---------------- 绘制 ----------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        track = self._track_rect()

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.CARD_HI))
        p.drawRoundedRect(track, 4, 4)

        if self._duration > 0:
            x1, x2 = self._x_of(self._start), self._x_of(self._end)
            span = QRectF(x1, track.top(), max(2.0, x2 - x1), track.height())
            p.setBrush(QColor(theme.ACCENT_DIM))
            p.setPen(QPen(QColor(theme.ACCENT), 1))
            p.drawRoundedRect(span, 4, 4)

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            for x in (x1, x2):
                p.drawRoundedRect(QRectF(x - HANDLE_W / 2, 16, HANDLE_W, 24), 4, 4)

            font = QFont(self.font())
            font.setPointSizeF(9.0)
            p.setFont(font)
            metrics = p.fontMetrics()

            start_txt = fmt_clock(self._start)
            end_txt = fmt_clock(self._end)
            dur_txt = fmt_clock(self._end - self._start)

            sw = metrics.horizontalAdvance(start_txt)
            ew = metrics.horizontalAdvance(end_txt)
            dw = metrics.horizontalAdvance(dur_txt)

            sx = min(max(0.0, x1 - sw / 2.0), max(0.0, self.width() - sw))
            ex = min(max(0.0, x2 - ew / 2.0), max(0.0, self.width() - ew))

            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(sx, 0, sw, 16), Qt.AlignLeft | Qt.AlignVCenter, start_txt)
            p.drawText(QRectF(ex, 0, ew, 16), Qt.AlignLeft | Qt.AlignVCenter, end_txt)

            # 中间显示选中时长，空间不够就让位给起止刻度
            cx = (x1 + x2) / 2.0 - dw / 2.0
            if (
                x2 - x1 > dw + 40
                and cx > sx + sw + 6
                and cx + dw < ex - 6
            ):
                p.setPen(QColor(theme.ACCENT))
                p.drawText(
                    QRectF(cx, 0, dw, 16), Qt.AlignLeft | Qt.AlignVCenter, dur_txt
                )
        else:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "载入文件后可拖动选择范围")
        p.end()

    # ---------------- 交互 ----------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._duration <= 0 or event.button() != Qt.LeftButton:
            return
        x = event.position().x()
        x1, x2 = self._x_of(self._start), self._x_of(self._end)
        if abs(x - x1) <= abs(x - x2) and abs(x - x1) <= 12:
            self._drag = "start"
        elif abs(x - x2) <= 12:
            self._drag = "end"
        elif x1 < x < x2:
            self._drag = "move"
            self._grab_offset = x - x1
        else:
            self._drag = "end"
            self.set_values(self._start, self._t_of(x))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._duration <= 0:
            return
        x = event.position().x()
        if self._drag is None:
            x1, x2 = self._x_of(self._start), self._x_of(self._end)
            near = min(abs(x - x1), abs(x - x2)) <= 12 or x1 < x < x2
            self.setCursor(Qt.SizeHorCursor if near else Qt.PointingHandCursor)
            return

        t = self._t_of(x)
        if self._drag == "start":
            self.set_values(min(t, self._end - MIN_SPAN), self._end)
        elif self._drag == "end":
            self.set_values(self._start, max(t, self._start + MIN_SPAN))
        else:
            span = self._end - self._start
            new_start = max(0.0, min(self._duration - span, self._t_of(x - self._grab_offset)))
            self.set_values(new_start, new_start + span)
        self.changed.emit(self._start, self._end)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None

    def enterEvent(self, event) -> None:  # noqa: N802
        self.setCursor(Qt.PointingHandCursor)
