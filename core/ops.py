"""五种操作 → ffmpeg 参数列表。唯一需要懂 ffmpeg 细节的地方。

对外只暴露 build()/suggest_output()/describe()，UI 不需要知道任何 ffmpeg 参数。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .ffmpeg import MediaInfo

OP_LABELS = {
    "trim": "截取",
    "video": "仅视频",
    "audio": "仅音频",
    "speed": "变速",
    "crop": "裁剪",
}

AUDIO_CONTAINER = {
    "aac": ".m4a",
    "mp3": ".mp3",
    "opus": ".opus",
    "vorbis": ".ogg",
    "flac": ".flac",
    "ac3": ".ac3",
    "eac3": ".m4a",
    "alac": ".m4a",
}

ENCODE_ARGS = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


@dataclass
class OpParams:
    op: str = "trim"
    start: float = 0.0
    duration: float = 0.0
    exact: bool = False
    speed: float = 1.0
    crop_w: int = 0
    crop_h: int = 0
    crop_x: int = 0
    crop_y: int = 0

    def clone(self) -> "OpParams":
        return OpParams(**vars(self))


@dataclass
class Command:
    argv: list[str]
    expected_seconds: float
    needs_encode: bool
    note: str


def atempo_chain(speed: float) -> str:
    """atempo 单次仅支持 0.5–2.0，超出范围需串联。"""
    speed = max(0.01, float(speed))
    factors: list[float] = []
    remain = speed
    while remain > 2.0 + 1e-9:
        factors.append(2.0)
        remain /= 2.0
    while remain < 0.5 - 1e-9:
        factors.append(0.5)
        remain /= 0.5
    factors.append(remain)
    return ",".join(f"atempo={f:.6g}" for f in factors)


def validate(params: OpParams, info: MediaInfo) -> str | None:
    """返回人话错误信息；None 表示可以执行。"""
    if params.op in ("video", "speed", "crop") and not info.has_video:
        return "该文件没有视频流，无法执行此操作。"
    if params.op == "audio" and not info.has_audio:
        return "该文件没有音频流，无法提取音频。"
    if info.duration <= 0 and params.op in ("trim", "speed"):
        return "无法读取文件时长，请确认文件完整。"
    if params.op == "trim":
        if params.duration <= 0:
            return "截取时长必须大于 0。"
        if params.start < 0:
            return "起点不能为负数。"
        if info.duration and params.start >= info.duration:
            return "起点已超出视频总长度。"
    if params.op == "speed" and not (0.1 <= params.speed <= 10.0):
        return "倍速需在 0.1–10 之间。"
    if params.op == "crop":
        if params.crop_w < 2 or params.crop_h < 2:
            return "裁剪宽高至少 2 像素。"
        if info.width and info.height:
            if params.crop_x < 0 or params.crop_y < 0:
                return "裁剪起点不能为负数。"
            if params.crop_x + params.crop_w > info.width + 1:
                return "裁剪宽度超出画面右边。"
            if params.crop_y + params.crop_h > info.height + 1:
                return "裁剪高度超出画面下边。"
    return None


def build(
    ffmpeg: str,
    src: Path,
    dst: Path,
    params: OpParams,
    info: MediaInfo,
) -> Command:
    argv: list[str] = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-nostats",
        "-progress",
        "pipe:1",
        "-y",
    ]
    src_s = str(src)
    dst_s = str(dst)

    if params.op == "trim":
        if params.exact:
            # 精确：定位后重编码，切点可落在任意帧
            argv += [
                "-ss",
                f"{params.start:.3f}",
                "-i",
                src_s,
                "-t",
                f"{params.duration:.3f}",
            ]
            if info.has_video:
                argv += ENCODE_ARGS
            argv += ["-c:a", "aac", "-b:a", "192k"] if info.has_audio else ["-an"]
            argv += [dst_s]
            return Command(argv, params.duration, True, "重编码 · 切点精确到帧")

        # 流拷贝：秒级完成、无损，但切点会对齐到最近关键帧
        argv += [
            "-ss",
            f"{params.start:.3f}",
            "-t",
            f"{params.duration:.3f}",
            "-i",
            src_s,
            "-map",
            "0:v:0?",
            "-map",
            "0:a?",
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            dst_s,
        ]
        return Command(argv, params.duration, False, "流拷贝 · 无损、秒级完成，切点对齐关键帧")

    if params.op == "video":
        argv += ["-i", src_s, "-map", "0:v:0", "-c:v", "copy", "-an", dst_s]
        return Command(argv, info.duration, False, "仅保留视频 · 流拷贝")

    if params.op == "audio":
        codec = (info.acodec or "").lower()
        container = AUDIO_CONTAINER.get(codec)
        if container and dst.suffix.lower() == container:
            argv += ["-i", src_s, "-map", "0:a:0", "-c:a", "copy", "-vn", dst_s]
            return Command(argv, info.duration, False, "仅保留音频 · 流拷贝")
        argv += [
            "-i",
            src_s,
            "-map",
            "0:a:0",
            "-vn",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            dst_s,
        ]
        return Command(argv, info.duration, True, "转码为 AAC · 兼容性最好")

    if params.op == "speed":
        speed = params.speed
        argv += [
            "-i",
            src_s,
            "-filter:v",
            f"setpts=PTS/{speed:.6g}",
        ]
        if info.has_audio:
            argv += ["-filter:a", atempo_chain(speed)]
            argv += ["-c:a", "aac", "-b:a", "192k"]
        else:
            argv += ["-an"]
        argv += ENCODE_ARGS
        argv += [dst_s]
        expected = info.duration / speed if speed else info.duration
        return Command(argv, expected, True, f"{speed:g}× 变速 · 音画同步")

    if params.op == "crop":
        argv += [
            "-i",
            src_s,
            "-filter:v",
            f"crop={params.crop_w}:{params.crop_h}:{params.crop_x}:{params.crop_y}",
        ]
        argv += ENCODE_ARGS
        argv += ["-c:a", "copy"] if info.has_audio else ["-an"]
        argv += [dst_s]
        return Command(argv, info.duration, True, "裁剪 · 重编码")

    raise ValueError(f"未知操作：{params.op}")


def suggest_output(src: Path, params: OpParams, info: MediaInfo, out_dir: Path | None = None) -> Path:
    """默认输出名：原名_操作_时间范围，放在源目录或指定目录。"""
    folder = Path(out_dir) if out_dir else src.parent
    stamp = f"{params.start:.0f}s"
    if params.op == "trim":
        tag = f"trim_{stamp}-{params.start + params.duration:.0f}s"
    elif params.op == "speed":
        tag = f"speed_{params.speed:g}x"
    elif params.op == "crop":
        tag = f"crop_{params.crop_w}x{params.crop_h}"
    else:
        tag = params.op

    if params.op == "audio":
        codec = (info.acodec or "").lower()
        suffix = AUDIO_CONTAINER.get(codec, ".m4a")
    else:
        suffix = src.suffix or ".mp4"

    return unique_path(folder / f"{src.stem}_{tag}{suffix}")


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for i in range(2, 1000):
        cand = path.with_name(f"{stem}_{i}{suffix}")
        if not cand.exists():
            return cand
    return path
