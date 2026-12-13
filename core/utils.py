"""与 ffmpeg 无关的小工具。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def reveal_in_explorer(path: Path) -> None:
    """在资源管理器 / Finder 中定位到该文件。"""
    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", str(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path.parent)])
    except OSError:
        pass


def resource_path(name: str) -> Path:
    """定位随程序分发的资源；PyInstaller 打包后从解包目录读取。"""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / name


def human_size(num: int) -> str:
    size = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def is_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".vx_write_test"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False
