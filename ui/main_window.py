"""主窗口：单页工作台，一次拖入、一键出片。"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import Config
from core import ffmpeg, ops
from core.utils import is_writable_dir, resource_path, reveal_in_explorer
from ui import theme
from ui.job import FrameThread, JobThread
from ui.setup_dialog import FfmpegSetupDialog
from ui.widgets.preview import PreviewWidget
from ui.widgets.timeline import TrimBar

OP_ORDER = ["trim", "video", "audio", "speed", "crop"]
SHORT_TIP = "Ctrl+Enter 开始"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("VideoEditor4YWJ")
        self.setAcceptDrops(True)
        self._apply_icon()

        self.cfg = Config()
        self.ffmpeg_path: str = ""
        self.ffprobe_path: str = ""

        self.info: ffmpeg.MediaInfo | None = None
        self.current: Path | None = None
        self.queue: list[Path] = []
        self.queue_index = 0
        self.medias: dict[Path, ffmpeg.MediaInfo] = {}

        self.job: JobThread | None = None
        self._frame_threads: list[FrameThread] = []
        self._frame_seq = 0
        self._out_touched = False
        self._last_output: Path | None = None
        self._current_dst: Path | None = None
        self._failures: list[tuple[str, str]] = []
        self._succeeded = 0

        self._tmp = Path(tempfile.gettempdir()) / f"VideoEditor4YWJ-{os.getpid()}"
        self._tmp.mkdir(parents=True, exist_ok=True)
        self._frame_timer = QTimer(self)
        self._frame_timer.setSingleShot(True)
        self._frame_timer.timeout.connect(self._extract_preview)

        self._build()
        self._restore_geometry()
        self._init_ffmpeg()
        self._sync_chips()
        self._refresh()

    def _apply_icon(self) -> None:
        for name in ("icon.ico", "icon.png"):
            path = resource_path(name)
            if path.exists():
                icon = QIcon(str(path))
                if not icon.isNull():
                    self.setWindowIcon(icon)
                    return

    # ==================================================================
    # 构建界面
    # ==================================================================
    def _build(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(11)

        # ---------- 顶栏 ----------
        head = QHBoxLayout()
        head.setSpacing(10)
        self.lbl_name = QLabel("未载入文件")
        self.lbl_name.setStyleSheet("font-size:15px; font-weight:600;")
        head.addWidget(self.lbl_name)
        self.lbl_meta = QLabel("")
        self.lbl_meta.setStyleSheet(f"color:{theme.MUTED}; font-size:12px;")
        head.addWidget(self.lbl_meta)
        head.addStretch(1)

        btn_open_file = QPushButton("打开文件…")
        btn_open_file.setObjectName("ghost")
        btn_open_file.clicked.connect(self._pick_file)
        head.addWidget(btn_open_file)

        self.btn_ff = QPushButton("ffmpeg 未设置")
        self.btn_ff.setObjectName("ghost")
        self.btn_ff.setCursor(Qt.PointingHandCursor)
        self.btn_ff.setToolTip("点击修改 ffmpeg 路径")
        self.btn_ff.clicked.connect(self._setup_ffmpeg)
        head.addWidget(self.btn_ff)
        root.addLayout(head)

        # ---------- 预览 ----------
        self.preview = PreviewWidget()
        self.preview.cropChanged.connect(self._on_crop_changed)
        root.addWidget(self.preview, 1)

        # ---------- 批量列表 ----------
        self.list_queue = QListWidget()
        self.list_queue.setMaximumHeight(86)
        self.list_queue.hide()
        root.addWidget(self.list_queue)

        # ---------- 操作条 ----------
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.chip_group = QButtonGroup(self)
        self.chip_group.setExclusive(True)
        for i, key in enumerate(OP_ORDER):
            btn = QPushButton(ops.OP_LABELS[key])
            btn.setObjectName("chip")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumWidth(72)
            self.chip_group.addButton(btn, i)
            chips.addWidget(btn)
        chips.addStretch(1)
        self.lbl_tip = QLabel("")
        self.lbl_tip.setStyleSheet(f"color:{theme.MUTED}; font-size:12px;")
        chips.addWidget(self.lbl_tip)
        root.addLayout(chips)
        self.chip_group.idClicked.connect(self._on_op_changed)

        # ---------- 参数区 ----------
        self.stack = QStackedWidget()
        self.stack.setMinimumHeight(106)
        self.stack.addWidget(self._page_trim())
        self.stack.addWidget(self._page_video())
        self.stack.addWidget(self._page_audio())
        self.stack.addWidget(self._page_speed())
        self.stack.addWidget(self._page_crop())
        root.addWidget(self.stack)

        # ---------- 输出 ----------
        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        out_row.addWidget(self._muted("输出到"))
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("载入文件后自动生成")
        self.out_edit.textEdited.connect(lambda _t: setattr(self, "_out_touched", True))
        out_row.addWidget(self.out_edit, 1)
        btn_dir = QPushButton("…")
        btn_dir.setFixedWidth(34)
        btn_dir.setToolTip("选择输出文件夹")
        btn_dir.clicked.connect(self._pick_out_dir)
        out_row.addWidget(btn_dir)
        root.addLayout(out_row)

        # ---------- 操作 ----------
        act = QHBoxLayout()
        act.setSpacing(10)
        self.btn_log = QPushButton("命令明细")
        self.btn_log.setObjectName("ghost")
        self.btn_log.setCursor(Qt.PointingHandCursor)
        self.btn_log.clicked.connect(self._toggle_log)
        act.addWidget(self.btn_log)

        self.lbl_note = QLabel("")
        self.lbl_note.setStyleSheet(f"color:{theme.MUTED}; font-size:12px;")
        act.addWidget(self.lbl_note)
        act.addStretch(1)

        self.btn_open = QPushButton("打开文件夹")
        self.btn_open.clicked.connect(self._open_output)
        self.btn_open.hide()
        act.addWidget(self.btn_open)

        self.btn_run = QPushButton("开始")
        self.btn_run.setObjectName("primary")
        self.btn_run.setCursor(Qt.PointingHandCursor)
        self.btn_run.setToolTip(SHORT_TIP)
        self.btn_run.clicked.connect(self.start_job)
        act.addWidget(self.btn_run)
        root.addLayout(act)

        # ---------- 进度 ----------
        self.progress_box = QWidget()
        pb = QHBoxLayout(self.progress_box)
        pb.setContentsMargins(0, 0, 0, 0)
        pb.setSpacing(10)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        pb.addWidget(self.bar, 1)
        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet(f"color:{theme.MUTED}; font-size:12px;")
        self.lbl_status.setMinimumWidth(170)
        self.lbl_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        pb.addWidget(self.lbl_status)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self.cancel_job)
        pb.addWidget(self.btn_cancel)
        self.progress_box.hide()
        root.addWidget(self.progress_box)

        # ---------- 日志 ----------
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(150)
        font = QFont("Consolas")
        font.setPointSizeF(9.0)
        self.log.setFont(font)
        self.log.hide()
        root.addWidget(self.log)

        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start_job)
        # 所有控件就绪后手工同步一次预设高亮
        self._on_speed_slider(self.speed_slider.value())

    # ---------- 参数页 ----------
    def _page_trim(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.trim_bar = TrimBar()
        self.trim_bar.changed.connect(self._on_trim_changed)
        lay.addWidget(self.trim_bar)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._muted("起点"))
        self.ed_start = QLineEdit("00:00:00")
        self.ed_start.setFixedWidth(92)
        self.ed_start.editingFinished.connect(self._apply_start_text)
        row.addWidget(self.ed_start)

        row.addWidget(self._muted("时长"))
        self.ed_dur = QLineEdit("00:00:20")
        self.ed_dur.setFixedWidth(92)
        self.ed_dur.editingFinished.connect(self._apply_dur_text)
        row.addWidget(self.ed_dur)

        self.chk_exact = QCheckBox("精确剪切")
        self.chk_exact.setToolTip(
            "流拷贝速度极快但切点会对齐到最近关键帧；\n勾选后重新编码，切点精确到帧（较慢）"
        )
        self.chk_exact.toggled.connect(lambda _v: self._refresh())
        row.addWidget(self.chk_exact)
        row.addStretch(1)
        row.addWidget(self._muted("可直接填 90 或 1:30"))
        lay.addLayout(row)
        return page

    def _page_video(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self._plain("保留画面、丢弃声音。使用流拷贝，不需要重新编码。"))
        lay.addWidget(self._muted("无需其他参数，输出容器沿用原文件。"))
        self.lbl_video_plan = self._muted("")
        lay.addWidget(self.lbl_video_plan)
        lay.addStretch(1)
        return page

    def _page_audio(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self._plain("保留声音、丢弃画面。能直接拷贝就拷贝，不兼容时转 AAC。"))
        self.lbl_audio_info = self._muted("")
        lay.addWidget(self.lbl_audio_info)
        lay.addStretch(1)
        return page

    def _page_speed(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.speed_buttons: list[tuple[float, QPushButton]] = []
        for value in (0.5, 0.75, 1.0, 1.5, 2.0, 4.0):
            btn = QPushButton(f"{value:g}×")
            btn.setObjectName("chip")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumWidth(52)
            btn.clicked.connect(lambda _c=False, v=value: self._set_speed(v))
            self.speed_buttons.append((value, btn))
            row.addWidget(btn)
        row.addStretch(1)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(25, 400)
        self.speed_slider.setSingleStep(5)
        self.speed_slider.setValue(100)
        # 连接放在 setValue 之后：构建期触发信号会访问尚未创建的控件
        self.speed_slider.valueChanged.connect(self._on_speed_slider)
        row2.addWidget(self.speed_slider, 1)
        self.lbl_speed = QLabel("1×")
        self.lbl_speed.setFixedWidth(48)
        self.lbl_speed.setStyleSheet("font-weight:600;")
        row2.addWidget(self.lbl_speed)
        self.lbl_speed_eta = self._muted("")
        self.lbl_speed_eta.setMinimumWidth(140)
        row2.addWidget(self.lbl_speed_eta)
        lay.addLayout(row2)
        return page

    def _page_crop(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.sp_w = self._spin(2, 100000)
        self.sp_h = self._spin(2, 100000)
        self.sp_x = self._spin(0, 100000)
        self.sp_y = self._spin(0, 100000)
        for spin in (self.sp_w, self.sp_h, self.sp_x, self.sp_y):
            # 全部建好后再连接，避免构建期 setRange 触发信号时控件尚未就绪
            spin.valueChanged.connect(self._on_crop_spin)
        for label, spin in (
            ("宽", self.sp_w),
            ("高", self.sp_h),
            ("X", self.sp_x),
            ("Y", self.sp_y),
        ):
            row.addWidget(self._muted(label))
            row.addWidget(spin)
        row.addSpacing(8)
        for text, ratio in (("16:9", 16 / 9), ("9:16", 9 / 16), ("1:1", 1.0)):
            btn = QPushButton(text)
            btn.setObjectName("chip")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumWidth(50)
            btn.clicked.connect(lambda _c=False, r=ratio: self.preview.apply_aspect(r))
            row.addWidget(btn)
        btn_reset = QPushButton("全画面")
        btn_reset.setObjectName("chip")
        btn_reset.clicked.connect(self._reset_crop)
        row.addWidget(btn_reset)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self._muted("在预览画面上拖动矩形框也可直接设定区域。"))
        return page

    # ---------- 小部件工厂 ----------
    @staticmethod
    def _muted(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color:{theme.MUTED}; font-size:12px;")
        return lbl

    @staticmethod
    def _plain(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size:13px;")
        return lbl

    def _spin(self, low: int, high: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(low, high)
        spin.setFixedWidth(84)
        return spin

    # ==================================================================
    # ffmpeg 定位
    # ==================================================================
    def _init_ffmpeg(self) -> None:
        path = str(self.cfg.get("ffmpeg") or "")
        version = ffmpeg.verify(path) if path else None
        if not version:
            found = ffmpeg.autodetect()
            if found and ffmpeg.verify(found[0]):
                path = found[0]
                version = ffmpeg.verify(path)
        if version:
            self._adopt_ffmpeg(path, version)
        else:
            QTimer.singleShot(150, self._setup_ffmpeg)

    def _adopt_ffmpeg(self, path: str, version: str) -> None:
        self.ffmpeg_path = path
        self.ffprobe_path = ffmpeg.find_ffprobe(path) or ""
        self.cfg.set("ffmpeg", path)
        self.cfg.save()
        short = version.split("-")[0].split("_")[0]
        self.btn_ff.setText(f"●  ffmpeg {short}")
        self.btn_ff.setStyleSheet(f"color:{theme.SUCCESS}; font-size:12px;")
        self.btn_ff.setToolTip(f"{version}\n{path}\n点击修改路径")
        if self.current:
            self._schedule_preview()

    def _setup_ffmpeg(self) -> None:
        dialog = FfmpegSetupDialog(self.ffmpeg_path, self)
        if dialog.exec() and dialog.selected():
            version = ffmpeg.verify(dialog.selected())
            if version:
                self._adopt_ffmpeg(dialog.selected(), version)
                self._refresh()
                return
        if not self.ffmpeg_path:
            self.btn_ff.setText("●  ffmpeg 未设置")
            self.btn_ff.setStyleSheet(f"color:{theme.DANGER}; font-size:12px;")
            self._refresh()

    # ==================================================================
    # 载入文件
    # ==================================================================
    def _pick_file(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "选择视频或音频文件",
            "",
            "媒体文件 (*.mp4 *.mov *.mkv *.avi *.flv *.webm *.m4v *.ts *.mp3 *.m4a *.wav *.aac *.flac);;所有文件 (*)",
        )
        if paths:
            self.load_files([Path(p) for p in paths])

    def load_files(self, files: list[Path]) -> None:
        if self.job is not None:
            return
        files = [f for f in files if f.is_file()]
        if not files:
            return
        if not self.ffmpeg_path:
            self._setup_ffmpeg()
            if not self.ffmpeg_path:
                QMessageBox.warning(self, "需要 ffmpeg", "请先设置 ffmpeg 路径。")
                return

        # 逐个探测，直到找到第一个可用的媒体文件；排在它前面的非媒体文件直接剔除，
        # 否则“第一个文件是垃圾”会整批拒绝，用户还得自己挑出来重拖
        self.medias.clear()
        dropped: list[str] = []
        first: Path | None = None
        info: ffmpeg.MediaInfo | None = None
        start = 0
        for index, path in enumerate(files):
            probed = ffmpeg.probe(self.ffprobe_path, path, self.ffmpeg_path)
            self.medias[path] = probed
            if probed.has_video or probed.has_audio:
                first, info, start = path, probed, index
                break
            dropped.append(path.name)

        if first is None or info is None:
            names = "\n".join(dropped[:8]) + ("\n…" if len(dropped) > 8 else "")
            QMessageBox.warning(
                self,
                "无法识别的文件",
                f"没有找到可用的音视频文件：\n{names}",
            )
            return

        files = files[start:]
        notes: list[str] = []
        if dropped:
            notes.append("已忽略非媒体文件：" + "、".join(dropped))
        if info.warnings:
            notes.append("\n".join(info.warnings))
        if notes:
            self._log("\n\n".join(notes))

        self.queue = files
        self.queue_index = 0
        self.current = first
        self._out_touched = False
        self._failures.clear()
        self._succeeded = 0
        self.btn_open.hide()
        self.progress_box.hide()
        self.bar.setValue(0)

        self.info = info

        self.lbl_name.setText(info.display_name)
        self.lbl_meta.setText(info.summary)

        duration = info.duration or 0.0
        self.trim_bar.set_duration(duration)
        default_span = min(20.0, duration) if duration else 0.0
        self.trim_bar.set_values(0.0, default_span or duration)
        self._on_trim_changed(*self.trim_bar.values())

        if info.has_video:
            self.lbl_video_plan.setText(
                f"预计产物：{ffmpeg.fmt_clock(info.duration)} · "
                f"{info.width}×{info.height} · 无音轨 · {info.path.suffix or '.mp4'}"
            )
            self.preview.set_source_size(info.width, info.height)
            self.preview.reset_crop()
            self._set_crop_spins(0, 0, info.width, info.height)
            self.sp_w.setRange(2, max(2, info.width))
            self.sp_h.setRange(2, max(2, info.height))
            self.sp_x.setRange(0, max(0, info.width))
            self.sp_y.setRange(0, max(0, info.height))
        else:
            self.preview.clear()
        self.preview.set_crop_mode(self.current_op == "crop" and info.has_video)

        if info.has_audio:
            container = ops.AUDIO_CONTAINER.get((info.acodec or "").lower(), ".m4a")
            mode = "流拷贝" if container == ".m4a" or info.acodec in ops.AUDIO_CONTAINER else "转 AAC"
            self.lbl_audio_info.setText(f"音轨：{info.acodec or '未知'} → 输出 {container}（{mode}）")
        else:
            self.lbl_audio_info.setText("该文件没有音频流。")

        self._build_queue_list()
        self._refresh()
        self._on_speed_slider(self.speed_slider.value())
        self._schedule_preview()

    def _build_queue_list(self) -> None:
        self.list_queue.clear()
        if len(self.queue) <= 1:
            self.list_queue.hide()
            return
        for path in self.queue:
            item = QListWidgetItem(f"{path.name}    ·    待处理")
            self.list_queue.addItem(item)
        self.list_queue.show()

    def _set_queue_status(self, index: int, text: str, color: str | None = None) -> None:
        if index >= self.list_queue.count():
            return
        item = self.list_queue.item(index)
        name = self.queue[index].name
        item.setText(f"{name}    ·    {text}")

    # ==================================================================
    # 参数联动
    # ==================================================================
    @property
    def current_op(self) -> str:
        return OP_ORDER[max(0, self.chip_group.checkedId())]

    def _sync_chips(self) -> None:
        op = str(self.cfg.get("last_op") or "trim")
        index = OP_ORDER.index(op) if op in OP_ORDER else 0
        button = self.chip_group.button(index)
        if button:
            button.setChecked(True)
        self.stack.setCurrentIndex(index)
        self.preview.set_crop_mode(index == OP_ORDER.index("crop"))

    def _on_op_changed(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.preview.set_crop_mode(OP_ORDER[index] == "crop")
        if OP_ORDER[index] == "crop" and self.info and self.info.has_video:
            self._on_crop_changed(*self.preview.crop_pixels())
        self.cfg.set("last_op", OP_ORDER[index])
        self._refresh()

    def _on_trim_changed(self, start: float, end: float) -> None:
        self.ed_start.blockSignals(True)
        self.ed_dur.blockSignals(True)
        self.ed_start.setText(ffmpeg.fmt_clock(start))
        self.ed_dur.setText(ffmpeg.fmt_clock(end - start))
        self.ed_start.blockSignals(False)
        self.ed_dur.blockSignals(False)
        self._schedule_preview()
        self._refresh()

    def _restore_time_texts(self) -> None:
        start, end = self.trim_bar.values()
        self.ed_start.blockSignals(True)
        self.ed_dur.blockSignals(True)
        self.ed_start.setText(ffmpeg.fmt_clock(start))
        self.ed_dur.setText(ffmpeg.fmt_clock(end - start))
        self.ed_start.blockSignals(False)
        self.ed_dur.blockSignals(False)

    def _apply_start_text(self) -> None:
        value = ffmpeg.parse_clock_strict(self.ed_start.text())
        if value is None:
            self._restore_time_texts()
            return
        if self.info and self.info.duration:
            value = min(value, max(0.0, self.info.duration - 0.1))
        start, end = self.trim_bar.values()
        self.trim_bar.set_values(value, max(value + 0.1, end))
        self._on_trim_changed(*self.trim_bar.values())

    def _apply_dur_text(self) -> None:
        span = ffmpeg.parse_clock_strict(self.ed_dur.text())
        if span is None or span <= 0:
            self._restore_time_texts()
            return
        start, _end = self.trim_bar.values()
        self.trim_bar.set_values(start, start + span)
        self._on_trim_changed(*self.trim_bar.values())

    def _set_speed(self, value: float) -> None:
        self.speed_slider.setValue(int(round(value * 100)))

    def _on_speed_slider(self, value: int) -> None:
        ratio = value / 100.0
        self.lbl_speed.setText(f"{ratio:g}×")
        for preset, button in self.speed_buttons:
            button.setChecked(abs(preset - ratio) < 1e-6)
        if self.info and self.info.duration:
            self.lbl_speed_eta.setText(f"预计时长 {ffmpeg.fmt_clock(self.info.duration / ratio)}")
        self._refresh()

    def _on_crop_changed(self, x: int, y: int, w: int, h: int) -> None:
        self._set_crop_spins(x, y, w, h)
        self._refresh()

    def _set_crop_spins(self, x: int, y: int, w: int, h: int) -> None:
        for spin, value in (
            (self.sp_w, w),
            (self.sp_h, h),
            (self.sp_x, x),
            (self.sp_y, y),
        ):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)

    def _on_crop_spin(self) -> None:
        self.preview.set_crop_pixels(
            self.sp_x.value(), self.sp_y.value(), self.sp_w.value(), self.sp_h.value()
        )
        # 画布会做越界钳制，钳制后把真实值写回数值框，避免显示与执行不一致
        x, y, w, h = self.preview.crop_pixels()
        shown = (self.sp_x.value(), self.sp_y.value(), self.sp_w.value(), self.sp_h.value())
        if shown != (x, y, w, h):
            self._set_crop_spins(x, y, w, h)
        self._refresh()

    def _reset_crop(self) -> None:
        self.preview.reset_crop()

    # ==================================================================
    # 参数采集 / 命令预览
    # ==================================================================
    def _collect(self) -> ops.OpParams:
        params = ops.OpParams(op=self.current_op)
        start, end = self.trim_bar.values()
        params.start = start
        params.duration = max(0.0, end - start)
        params.exact = self.chk_exact.isChecked()
        params.speed = self.speed_slider.value() / 100.0
        x, y, w, h = self.preview.crop_pixels()
        params.crop_x, params.crop_y, params.crop_w, params.crop_h = x, y, w, h
        return params

    def _preview_command(self) -> ops.Command | None:
        if not (self.info and self.current and self.ffmpeg_path):
            return None
        params = self._collect()
        if ops.validate(params, self.info) is not None:
            return None
        dst = Path(self.out_edit.text().strip() or "out.mp4")
        try:
            return ops.build(self.ffmpeg_path, self.current, dst, params, self.info)
        except ValueError:
            return None

    def _refresh(self) -> None:
        busy = self.job is not None
        ready = self.info is not None and bool(self.ffmpeg_path) and not busy

        self.btn_run.setEnabled(ready)
        self.btn_run.setText("开始" if not busy else "处理中…")
        for btn in self.chip_group.buttons():
            btn.setEnabled(not busy)
        self.stack.setEnabled(not busy)
        self.out_edit.setEnabled(not busy)

        if self._out_touched:
            pass
        elif self.info and self.current:
            params = self._collect()
            out_dir = self.cfg.get("output_dir") or ""
            dst = self._suggest(self.current, params, self.info, Path(out_dir) if out_dir else None)
            self.out_edit.setText(str(dst))

        command = self._preview_command()
        if command:
            est = self._estimate(command)
            self.lbl_note.setText(f"{command.note}    ·    {est}")
        else:
            self.lbl_note.setText("")

        if len(self.queue) > 1:
            self.lbl_tip.setText(f"批量：{len(self.queue)} 个文件按同一参数处理")
        elif self.info:
            self.lbl_tip.setText(SHORT_TIP)
        else:
            self.lbl_tip.setText("拖入文件即可开始")

    def _suggest(
        self,
        src: Path,
        params: ops.OpParams,
        info: ffmpeg.MediaInfo,
        out_dir: Path | None,
    ) -> Path:
        return ops.suggest_output(src, params, info, out_dir)

    @staticmethod
    def _estimate(command: ops.Command) -> str:
        if not command.needs_encode:
            return "预计数秒完成"
        seconds = max(3, int(command.expected_seconds * 0.45))
        if seconds >= 120:
            return f"预计约 {seconds // 60} 分钟"
        return f"预计约 {seconds} 秒"

    # ==================================================================
    # 预览抽帧
    # ==================================================================
    def _schedule_preview(self) -> None:
        if not (self.info and self.info.has_video and self.ffmpeg_path and self.current):
            return
        self._frame_timer.start(280)

    def _extract_preview(self) -> None:
        if not (self.info and self.current and self.ffmpeg_path):
            return
        at = self.trim_bar.values()[0] if self.current_op == "trim" else 0.0
        if self.info.duration:
            at = min(at, max(0.0, self.info.duration - 0.3))
        self._frame_seq += 1
        seq = self._frame_seq
        source = self.current
        out = self._tmp / f"frame_{seq}.png"
        thread = FrameThread(self.ffmpeg_path, source, at, out, self)
        thread.ready.connect(
            lambda ok, path, _t, s=seq, src=source: self._on_frame(ok, path, s, src)
        )
        thread.finished.connect(lambda t=thread: self._drop_frame_thread(t))
        self._frame_threads.append(thread)
        thread.start()

    def _drop_frame_thread(self, thread: FrameThread) -> None:
        if thread in self._frame_threads:
            self._frame_threads.remove(thread)

    def _on_frame(self, ok: bool, path: str, seq: int, source: Path) -> None:
        if seq != self._frame_seq or not ok or not self.info or source != self.current:
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            return
        self.preview.set_media(pixmap, self.info.width, self.info.height)
        for old in self._tmp.glob("frame_*.png"):
            try:
                if old.name != f"frame_{seq}.png":
                    old.unlink()
            except OSError:
                pass

    # ==================================================================
    # 执行
    # ==================================================================
    def start_job(self) -> None:
        if self.job is not None:
            return
        if not self.ffmpeg_path:
            self._setup_ffmpeg()
            return
        if not self.queue or not self.current:
            self._pick_file()
            return
        params = self._collect()
        error = ops.validate(params, self.info) if self.info else "文件未就绪"
        if error:
            QMessageBox.warning(self, "参数有问题", error)
            return
        if not self._check_output_dir():
            return
        self.queue_index = 0
        self._failures.clear()
        self._succeeded = 0
        self.progress_box.show()
        self.bar.setValue(0)
        self._set_busy(True)
        self._run_next()

    def _check_output_dir(self) -> bool:
        text = self.out_edit.text().strip()
        if not text:
            QMessageBox.warning(self, "缺少输出路径", "请先指定输出文件路径。")
            return False
        target = Path(text)
        folder = target.parent if target.suffix else target
        if not is_writable_dir(folder):
            QMessageBox.warning(self, "无法写入", f"输出目录不可写：\n{folder}")
            return False
        return True

    def _output_for(self, src: Path, info: ffmpeg.MediaInfo, params: ops.OpParams) -> Path:
        text = self.out_edit.text().strip()
        if len(self.queue) == 1 and text:
            target = Path(text)
            if target.suffix:
                return target
            return ops.unique_path(target / ops.suggest_output(src, params, info).name)
        folder = Path(text).parent if text else None
        if folder and folder.exists():
            return ops.suggest_output(src, params, info, folder)
        return ops.suggest_output(src, params, info)

    def _run_next(self) -> None:
        if self.queue_index >= len(self.queue):
            self._finish_all()
            return

        src = self.queue[self.queue_index]
        info = self.medias.get(src)
        if info is None:
            info = ffmpeg.probe(self.ffprobe_path, src, self.ffmpeg_path)
            self.medias[src] = info

        params = self._collect()
        error = ops.validate(params, info)
        if error:
            self._set_queue_status(self.queue_index, "跳过（参数不适用）")
            self._log(f"[跳过] {src.name}：{error}")
            self._failures.append((src.name, f"跳过：{error}"))
            self.queue_index += 1
            self._run_next()
            return

        dst = self._output_for(src, info, params)
        if dst.exists():
            # 绝不覆盖已有文件：这样取消或失败时的清理才不会误删用户的旧成片
            dst = ops.unique_path(dst)
        if len(self.queue) == 1 and str(dst) != self.out_edit.text().strip():
            self.out_edit.setText(str(dst))
            self._out_touched = True

        try:
            command = ops.build(self.ffmpeg_path, src, dst, params, info)
        except ValueError as exc:
            self._set_queue_status(self.queue_index, "失败")
            self._log(f"[失败] {exc}")
            self._failures.append((src.name, str(exc)))
            self.queue_index += 1
            self._run_next()
            return

        self._current_dst = dst
        self.bar.setValue(0)
        self._set_queue_status(self.queue_index, "处理中…")
        self.lbl_status.setText(f"0%  ·  共 {ffmpeg.fmt_clock(command.expected_seconds)}")
        self.log.setPlainText(" ".join(command.argv))

        self.job = JobThread(command.argv, command.expected_seconds, self)
        self.job.progress.connect(self._on_progress)
        self.job.done.connect(self._on_job_done)
        self.job.start()

    def _on_progress(self, percent: float, clock: str, eta: float) -> None:
        self.bar.setValue(int(percent * 10))
        if eta >= 0:
            self.lbl_status.setText(f"{percent:.0f}%  ·  {clock}  ·  剩余 {int(eta)}s")
        else:
            self.lbl_status.setText(f"{percent:.0f}%  ·  {clock}")

    def _on_job_done(self, code: int, err_lines: list) -> None:
        job = self.job
        self.job = None
        cancelled = bool(job and job.cancelled)
        dst = self._current_dst
        name = self.queue[self.queue_index].name if self.queue_index < len(self.queue) else ""

        if code == 0:
            self.bar.setValue(1000)
            self._succeeded += 1
            self._set_queue_status(self.queue_index, "完成")
            self.lbl_status.setText("完成")
            self._last_output = dst
            if dst:
                self.btn_open.show()
            self.queue_index += 1
            self._run_next()
            return

        if cancelled or code == -2:
            self.bar.setValue(0)
            self.lbl_status.setText("已取消")
            self._discard_partial(dst)
            self._set_queue_status(self.queue_index, "已取消")
            self._finish_all()
            return

        tail = [line for line in (err_lines or []) if line.strip()]
        message = tail[-1] if tail else f"ffmpeg 退出码 {code}"
        self._log("\n".join(tail[-8:]))
        self._set_queue_status(self.queue_index, "失败")
        self._failures.append((name, self._humanize(message)))
        self._discard_partial(dst)
        # 失败不阻塞后续文件
        self.queue_index += 1
        self._run_next()

    def _discard_partial(self, dst: Path | None) -> None:
        """清理半成品。输出路径在 _run_next 里保证是新建的，不会误删旧文件。"""
        if not dst:
            return
        try:
            Path(dst).unlink(missing_ok=True)
        except OSError:
            pass

    def _humanize(self, message: str) -> str:
        low = message.lower()
        if "no such file" in low:
            return "源文件或输出目录不存在。\n\n原始信息：" + message
        if "permission denied" in low:
            return "没有写入权限，请换一个输出位置。\n\n原始信息：" + message
        if "invalid argument" in low and "codec" in low:
            return "流拷贝不支持该格式组合，可勾选「精确剪切」或改用其他输出格式。\n\n原始信息：" + message
        if "unknown encoder" in low:
            return "当前 ffmpeg 未包含所需编码器，请换用完整版构建。\n\n原始信息：" + message
        return "ffmpeg 报错：\n\n" + message

    def _finish_all(self) -> None:
        if self.queue_index >= len(self.queue):
            if self._succeeded == 0 and self._failures:
                self.lbl_status.setText("没有文件处理成功")
            elif len(self.queue) > 1:
                self.lbl_status.setText(
                    f"全部结束（成功 {self._succeeded}/{len(self.queue)}）"
                )
        self.progress_box.show()
        self._set_busy(False)
        if self._failures:
            self._show_failures()

    def _show_failures(self) -> None:
        """批量结束后汇总一次，不在每个文件失败时弹窗打断。"""
        lines = [f"· {name}\n  {msg}" for name, msg in self._failures[:5]]
        text = "\n\n".join(lines)
        if len(self._failures) > 5:
            text += f"\n\n… 另有 {len(self._failures) - 5} 个"
        QMessageBox.warning(self, f"{len(self._failures)} 个文件未处理成功", text)
        self._failures.clear()

    def _set_busy(self, busy: bool) -> None:
        self.btn_cancel.setEnabled(busy)
        self.btn_run.setEnabled(not busy)
        self.btn_run.setText("处理中…" if busy else "开始")
        for btn in self.chip_group.buttons():
            btn.setEnabled(not busy)
        self.stack.setEnabled(not busy)
        self.out_edit.setEnabled(not busy)
        if not busy:
            self.btn_run.setText("开始")
            self._refresh()

    def cancel_job(self) -> None:
        if self.job is not None:
            self.job.cancel()
            self.lbl_status.setText("正在取消…")
            self.btn_cancel.setEnabled(False)

    def _open_output(self) -> None:
        candidates = [self._last_output]
        text = self.out_edit.text().strip()
        if text:
            candidates.append(Path(text))
        for candidate in candidates:
            if candidate and Path(candidate).exists():
                reveal_in_explorer(Path(candidate))
                return

    # ==================================================================
    # 杂项
    # ==================================================================
    def _pick_out_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "选择输出文件夹", str(Path(self.out_edit.text()).parent) if self.out_edit.text() else ""
        )
        if not folder:
            return
        self.cfg.set("output_dir", folder)
        self._out_touched = False
        if self.info and self.current:
            params = self._collect()
            self.out_edit.setText(str(self._suggest(self.current, params, self.info, Path(folder))))

    def _toggle_log(self) -> None:
        visible = not self.log.isVisible()
        self.log.setVisible(visible)
        self.btn_log.setText("收起明细" if visible else "命令明细")
        command = self._preview_command()
        if visible and command:
            self.log.setPlainText(" ".join(command.argv))

    def _log(self, text: str) -> None:
        self.log.show()
        self.btn_log.setText("收起明细")
        self.log.setPlainText(text)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() and self.job is None:
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        files = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        files = [f for f in files if f.is_file()]
        if files:
            self.load_files(files)

    def _restore_geometry(self) -> None:
        try:
            size = self.cfg.get("window_size") or [1100, 780]
            self.resize(QSize(int(size[0]), int(size[1])))
            pos = self.cfg.get("window_pos") or []
            if len(pos) == 2:
                self.move(int(pos[0]), int(pos[1]))
        except (TypeError, ValueError, IndexError):
            self.resize(1100, 780)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.job is not None:
            answer = QMessageBox.question(
                self,
                "任务进行中",
                "当前任务尚未完成，确定要退出吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.job.cancel()
            self.job.wait(3000)

        self.cfg.set("window_size", [self.width(), self.height()])
        self.cfg.set("window_pos", [self.x(), self.y()])
        self.cfg.save()
        for png in self._tmp.glob("frame_*.png"):
            try:
                png.unlink()
            except OSError:
                pass
        super().closeEvent(event)
