"""预览画布：显示抽帧画面，裁剪模式下可直接框选。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from ui import theme

HANDLE = 9
MIN_NORM = 0.02


class PreviewWidget(QWidget):
    cropChanged = Signal(int, int, int, int)  # x, y, w, h（源像素）
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.ArrowCursor)
        self.setAcceptDrops(False)

        self._pixmap: QPixmap | None = None
        self._src_w = 0
        self._src_h = 0
        self._crop_mode = False
        self._crop_n = QRectF(0.0, 0.0, 1.0, 1.0)
        self._drag: str | None = None
        self._anchor = QPointF()
        self._move_origin = QPointF()

    # ---------------- 数据 ----------------
    def set_source_size(self, src_w: int, src_h: int) -> None:
        """先登记源尺寸，裁剪框即可用，不必等画面抽帧完成。"""
        self._src_w = max(0, int(src_w))
        self._src_h = max(0, int(src_h))
        self.update()

    def set_media(self, pixmap: QPixmap | None, src_w: int, src_h: int) -> None:
        self._pixmap = pixmap
        self.set_source_size(src_w, src_h)

    def clear(self) -> None:
        self._pixmap = None
        self._src_w = self._src_h = 0
        self._crop_n = QRectF(0.0, 0.0, 1.0, 1.0)
        self.update()

    def set_crop_mode(self, enabled: bool) -> None:
        self._crop_mode = bool(enabled) and self._src_w > 0
        self.setCursor(Qt.CrossCursor if self._crop_mode else Qt.ArrowCursor)
        self.update()
        if self._crop_mode:
            self._emit_crop()

    @property
    def crop_mode(self) -> bool:
        return self._crop_mode

    def crop_pixels(self) -> tuple[int, int, int, int]:
        if not (self._src_w and self._src_h):
            return 0, 0, 0, 0
        n = self._crop_n
        w = max(2, int(round(n.width() * self._src_w)))
        h = max(2, int(round(n.height() * self._src_h)))
        w -= w % 2
        h -= h % 2
        x = int(round(n.x() * self._src_w))
        y = int(round(n.y() * self._src_h))
        x = max(0, min(x, self._src_w - w))
        y = max(0, min(y, self._src_h - h))
        return x, y, w, h

    def set_crop_pixels(self, x: int, y: int, w: int, h: int) -> None:
        if not (self._src_w and self._src_h):
            return
        nw = min(1.0, max(MIN_NORM, w / self._src_w))
        nh = min(1.0, max(MIN_NORM, h / self._src_h))
        nx = min(1.0 - nw, max(0.0, x / self._src_w))
        ny = min(1.0 - nh, max(0.0, y / self._src_h))
        self._crop_n = QRectF(nx, ny, nw, nh)
        self.update()

    def reset_crop(self) -> None:
        self._crop_n = QRectF(0.0, 0.0, 1.0, 1.0)
        self.update()
        self._emit_crop()

    def apply_aspect(self, ratio: float) -> None:
        """把裁剪框调成指定宽高比，保持中心不动。"""
        if not (self._src_w and self._src_h) or ratio <= 0:
            return
        center = self._crop_n.center()
        img_ratio = self._src_w / self._src_h
        nw = self._crop_n.width()
        nh = nw * img_ratio / ratio
        if nh > 1.0:
            nh = 1.0
            nw = nh * ratio / img_ratio
        nx = min(1.0 - nw, max(0.0, center.x() - nw / 2))
        ny = min(1.0 - nh, max(0.0, center.y() - nh / 2))
        self._crop_n = QRectF(nx, ny, max(MIN_NORM, nw), max(MIN_NORM, nh))
        self.update()
        self._emit_crop()

    # ---------------- 几何换算 ----------------
    def _image_rect(self) -> QRectF:
        if self._pixmap is None or self._pixmap.isNull():
            return QRectF()
        pw, ph = self._pixmap.width(), self._pixmap.height()
        if pw <= 0 or ph <= 0:
            return QRectF()
        area = QRectF(self.rect()).adjusted(10, 10, -10, -10)
        scale = min(area.width() / pw, area.height() / ph)
        w, h = pw * scale, ph * scale
        return QRectF(
            area.left() + (area.width() - w) / 2,
            area.top() + (area.height() - h) / 2,
            w,
            h,
        )

    def _crop_rect(self) -> QRectF:
        img = self._image_rect()
        if img.isEmpty():
            return QRectF()
        n = self._crop_n
        return QRectF(
            img.x() + n.x() * img.width(),
            img.y() + n.y() * img.height(),
            n.width() * img.width(),
            n.height() * img.height(),
        )

    def _norm_of(self, pos: QPointF) -> QPointF:
        img = self._image_rect()
        if img.width() <= 0 or img.height() <= 0:
            return QPointF(0.0, 0.0)
        nx = (pos.x() - img.x()) / img.width()
        ny = (pos.y() - img.y()) / img.height()
        return QPointF(min(1.0, max(0.0, nx)), min(1.0, max(0.0, ny)))

    def _emit_crop(self) -> None:
        x, y, w, h = self.crop_pixels()
        if w and h:
            self.cropChanged.emit(x, y, w, h)

    # ---------------- 绘制 ----------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#121417"))
        p.drawRoundedRect(outer, 8, 8)

        if self._pixmap is None or self._pixmap.isNull():
            pen = QPen(QColor(theme.BORDER), 1, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(outer.adjusted(8, 8, -8, -8), 6, 6)
            p.setPen(QColor(theme.MUTED))
            font = QFont(self.font())
            font.setPointSizeF(10.5)
            p.setFont(font)
            p.drawText(self.rect(), Qt.AlignCenter, "把视频文件拖到这里")
            p.end()
            return

        img = self._image_rect()
        p.drawPixmap(img, self._pixmap, QRectF(self._pixmap.rect()))

        if self._crop_mode:
            crop = self._crop_rect()
            shade = QColor(0, 0, 0, 130)
            p.setPen(Qt.NoPen)
            p.setBrush(shade)
            p.drawRect(QRectF(img.left(), img.top(), img.width(), crop.top() - img.top()))
            p.drawRect(QRectF(img.left(), crop.bottom(), img.width(), img.bottom() - crop.bottom()))
            p.drawRect(QRectF(img.left(), crop.top(), crop.left() - img.left(), crop.height()))
            p.drawRect(QRectF(crop.right(), crop.top(), img.right() - crop.right(), crop.height()))

            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(theme.ACCENT), 1.4))
            p.drawRect(crop)

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            for cx, cy in (
                (crop.left(), crop.top()),
                (crop.right(), crop.top()),
                (crop.left(), crop.bottom()),
                (crop.right(), crop.bottom()),
            ):
                p.drawRect(QRectF(cx - HANDLE / 2, cy - HANDLE / 2, HANDLE, HANDLE))

            x, y, w, h = self.crop_pixels()
            font = QFont(self.font())
            font.setPointSizeF(9.0)
            p.setFont(font)
            text = f"{w} × {h}  @ {x},{y}"
            metrics = p.fontMetrics()
            tw = metrics.horizontalAdvance(text) + 12
            tag = QRectF(crop.left(), max(img.top() + 2, crop.top() - 24), tw, 19)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawRoundedRect(tag, 4, 4)
            p.setPen(QColor(theme.TEXT))
            p.drawText(tag, Qt.AlignCenter, text)
        p.end()

    # ---------------- 交互 ----------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._crop_mode or event.button() != Qt.LeftButton:
            return
        pos = event.position()
        crop = self._crop_rect()
        if crop.isEmpty():
            return
        corners = {
            "tl": QPointF(crop.left(), crop.top()),
            "tr": QPointF(crop.right(), crop.top()),
            "bl": QPointF(crop.left(), crop.bottom()),
            "br": QPointF(crop.right(), crop.bottom()),
        }
        for name, corner in corners.items():
            if (pos - corner).manhattanLength() <= HANDLE + 5:
                self._drag = name
                self._anchor = QPointF(
                    crop.right() if "l" in name else crop.left(),
                    crop.bottom() if "t" in name else crop.top(),
                )
                self._anchor = self._norm_of(self._anchor)
                return
        if crop.contains(pos):
            self._drag = "move"
            self._move_origin = self._norm_of(pos)
            self._crop_start = QRectF(self._crop_n)
            return
        self._drag = "new"
        self._anchor = self._norm_of(pos)
        self._crop_n = QRectF(self._anchor, self._anchor)
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._crop_mode:
            return
        pos = event.position()
        if self._drag is None:
            crop = self._crop_rect()
            near = False
            if not crop.isEmpty():
                for corner in (
                    QPointF(crop.left(), crop.top()),
                    QPointF(crop.right(), crop.top()),
                    QPointF(crop.left(), crop.bottom()),
                    QPointF(crop.right(), crop.bottom()),
                ):
                    if (pos - corner).manhattanLength() <= HANDLE + 5:
                        near = True
                        break
            self.setCursor(Qt.SizeFDiagCursor if near else Qt.CrossCursor)
            return

        n = self._norm_of(pos)
        if self._drag == "new":
            self._crop_n = self._rect_between(self._anchor, n)
        elif self._drag == "move":
            start = getattr(self, "_crop_start", QRectF(self._crop_n))
            dx = n.x() - self._move_origin.x()
            dy = n.y() - self._move_origin.y()
            nx = min(1.0 - start.width(), max(0.0, start.x() + dx))
            ny = min(1.0 - start.height(), max(0.0, start.y() + dy))
            self._crop_n = QRectF(nx, ny, start.width(), start.height())
        else:
            self._crop_n = self._rect_between(self._anchor, n)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag is None:
            return
        self._drag = None
        if self._crop_n.width() < MIN_NORM or self._crop_n.height() < MIN_NORM:
            self._crop_n = QRectF(0.0, 0.0, 1.0, 1.0)
        self.update()
        self._emit_crop()

    @staticmethod
    def _rect_between(a: QPointF, b: QPointF) -> QRectF:
        x1, x2 = sorted((a.x(), b.x()))
        y1, y2 = sorted((a.y(), b.y()))
        return QRectF(x1, y1, max(MIN_NORM, x2 - x1), max(MIN_NORM, y2 - y1))
