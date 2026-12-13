"""首次启动的 ffmpeg 定位对话框——只在需要时出现一次。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from core import ffmpeg
from ui import theme


class FfmpegSetupDialog(QDialog):
    def __init__(self, current: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置 ffmpeg")
        self.setMinimumWidth(560)
        self._path = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        title = QLabel("找不到 ffmpeg")
        title.setStyleSheet("font-size:15px; font-weight:600;")
        root.addWidget(title)

        desc = QLabel(
            "本软件只负责调用 ffmpeg，不内置它。请指定 ffmpeg 可执行文件的位置；\n"
            "若机器上已安装，可点「自动探测」再试。"
        )
        desc.setStyleSheet(f"color:{theme.MUTED};")
        root.addWidget(desc)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.edit = QLineEdit(current)
        self.edit.setPlaceholderText(r"例如 C:\ffmpeg\bin\ffmpeg.exe")
        self.edit.textChanged.connect(self._on_text)
        row.addWidget(self.edit, 1)
        btn_browse = QPushButton("浏览…")
        btn_browse.clicked.connect(self._browse)
        row.addWidget(btn_browse)
        root.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        btn_detect = QPushButton("自动探测")
        btn_detect.clicked.connect(self._detect)
        row2.addWidget(btn_detect)
        link = QLabel(
            f'<a href="{ffmpeg.FFMPEG_DOWNLOAD_URL}" style="color:{theme.ACCENT};'
            'text-decoration:none;">从 ffmpeg 官网下载</a>'
        )
        link.setOpenExternalLinks(True)
        link.setCursor(Qt.PointingHandCursor)
        row2.addWidget(link)
        row2.addStretch(1)
        root.addLayout(row2)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color:{theme.MUTED};")
        root.addWidget(self.status)

        foot = QHBoxLayout()
        foot.addStretch(1)
        self.btn_ok = QPushButton("确定")
        self.btn_ok.setObjectName("primary")
        self.btn_ok.clicked.connect(self._accept)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        foot.addWidget(btn_cancel)
        foot.addWidget(self.btn_ok)
        root.addLayout(foot)

        if current:
            self._probe(current)
        else:
            self._detect(silent=True)

    # ------------- 内部 -------------
    def _on_text(self, text: str) -> None:
        self.status.setText("")
        self._path = text.strip()

    def _browse(self) -> None:
        pattern = "ffmpeg*" if not ffmpeg.IS_WINDOWS else "ffmpeg*.exe"
        path, _ = QFileDialog.getOpenFileName(self, "选择 ffmpeg 可执行文件", "", pattern)
        if path:
            self.edit.setText(path)
            self._probe(path)

    def _detect(self, silent: bool = False) -> None:
        found = ffmpeg.autodetect()
        if not found:
            if not silent:
                self.status.setText("未能在 PATH 与常见目录中找到 ffmpeg，请手动指定。")
            return
        self.edit.setText(found[0])
        self._probe(found[0])

    def _probe(self, path: str) -> bool:
        version = ffmpeg.verify(path)
        if not version:
            self.status.setText("该路径不是可用的 ffmpeg 可执行文件。")
            self.status.setStyleSheet(f"color:{theme.DANGER};")
            self._path = ""
            return False
        self._path = path
        self.status.setText(f"已就绪：ffmpeg {version}")
        self.status.setStyleSheet(f"color:{theme.SUCCESS};")
        return True

    def _accept(self) -> None:
        text = self.edit.text().strip()
        if not text:
            self.status.setText("请先指定 ffmpeg 路径。")
            self.status.setStyleSheet(f"color:{theme.DANGER};")
            return
        if not self._probe(text):
            return
        self.accept()

    # ------------- 结果 -------------
    def selected(self) -> str:
        return self._path
