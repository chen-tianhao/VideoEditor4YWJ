"""由 assets/icon.svg 生成多尺寸 PNG 与 Windows .ico。

运行：python tools/make_icon.py
依赖 PySide6 自带的 QtSvg，无需额外安装任何东西。
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# 渲染图标不需要窗口系统，默认用离屏插件，避免在无显示环境里崩溃
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

SVG = ROOT / "assets" / "icon.svg"
OUT_PNG = ROOT / "assets" / "icon.png"
OUT_ICO = ROOT / "assets" / "icon.ico"
SIZES = [16, 24, 32, 48, 64, 128, 256]


def render(size: int) -> QImage:
    renderer = QSvgRenderer(str(SVG))
    if not renderer.isValid():
        raise SystemExit(f"无法解析 {SVG}")
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(0x00000000)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    renderer.render(painter)
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    # QByteArray 必须保持引用：QBuffer 只保存指针，临时对象被回收会段错误
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise SystemExit("PNG 编码失败")
    buffer.close()
    return bytes(data)


def write_ico(path: Path, payloads: list[tuple[int, bytes]]) -> None:
    """手工拼 ICONDIR；Vista 以后的 Windows 支持直接内嵌 PNG。"""
    header = struct.pack("<HHH", 0, 1, len(payloads))
    offset = 6 + 16 * len(payloads)
    entries = b""
    body = b""
    for size, data in payloads:
        dim = 0 if size >= 256 else size  # 256 在目录项里用 0 表示
        entries += struct.pack(
            "<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset
        )
        offset += len(data)
        body += data
    path.write_bytes(header + entries + body)


def main() -> int:
    QGuiApplication(sys.argv)
    payloads: list[tuple[int, bytes]] = []
    for size in SIZES:
        image = render(size)
        payloads.append((size, png_bytes(image)))
        print(f"  {size:>3}×{size:<3} {len(payloads[-1][1]) / 1024:6.1f} KB")

    render(256).save(str(OUT_PNG), "PNG")
    write_ico(OUT_ICO, payloads)
    print(f"生成 {OUT_PNG.relative_to(ROOT)}  ({OUT_PNG.stat().st_size // 1024} KB)")
    print(f"生成 {OUT_ICO.relative_to(ROOT)}  ({OUT_ICO.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
