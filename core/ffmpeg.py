"""ffmpeg / ffprobe 的定位、探测与执行封装。

约定：本模块不依赖 Qt，可单独用命令行测试。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

IS_WINDOWS = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
EXE = ".exe" if IS_WINDOWS else ""

FFMPEG_DOWNLOAD_URL = "https://ffmpeg.org/download.html"

_POPEN_KW = dict(
    stdin=subprocess.DEVNULL,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
    encoding="utf-8",
    errors="replace",
    creationflags=NO_WINDOW,
)


# --------------------------------------------------------------------------
# 定位
# --------------------------------------------------------------------------
def _search_dirs() -> list[Path]:
    dirs: list[Path] = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "ProgramData"):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base))
    home = Path.home()
    dirs += [
        home / "scoop" / "shims",
        home / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links",
        Path("C:/ffmpeg/bin"),
        Path("C:/ffmpeg"),
        Path("/usr/local/bin"),
        Path("/opt/homebrew/bin"),
        Path("/usr/bin"),
    ]
    return dirs


def autodetect() -> tuple[str, str] | None:
    """依次尝试 PATH、常见安装目录；找到成对的 ffmpeg/ffprobe 才返回。"""
    for name in ("ffmpeg", "ffmpeg" + EXE):
        hit = shutil.which(name)
        if hit:
            probe = _sibling(hit, "ffprobe")
            if probe:
                return str(Path(hit)), probe
    for d in _search_dirs():
        for sub in ("", "bin"):
            cand = d / sub / ("ffmpeg" + EXE) if sub else d / ("ffmpeg" + EXE)
            if cand.is_file():
                probe = _sibling(str(cand), "ffprobe")
                if probe:
                    return str(cand), probe
    return None


def _sibling(ffmpeg_path: str, name: str) -> str | None:
    p = Path(ffmpeg_path)
    for cand in (
        p.with_name(name + (p.suffix or EXE)),
        p.with_name(name + EXE),
    ):
        if cand.is_file():
            return str(cand)
    hit = shutil.which(name)
    return str(Path(hit)) if hit else None


def find_ffprobe(ffmpeg_path: str) -> str | None:
    return _sibling(ffmpeg_path, "ffprobe")


def verify(ffmpeg_path: str) -> str | None:
    """返回版本号字符串；不可用则返回 None。"""
    if not ffmpeg_path or not Path(ffmpeg_path).is_file():
        return None
    try:
        out = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    first = (out.stdout or "").splitlines()[0] if out.stdout else ""
    parts = first.split()
    if len(parts) >= 3 and parts[0].lower().startswith("ffmpeg"):
        return parts[2]
    return "unknown"


# --------------------------------------------------------------------------
# 探测
# --------------------------------------------------------------------------
@dataclass
class MediaInfo:
    path: Path
    duration: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    vcodec: str = ""
    acodec: str = ""
    has_video: bool = False
    has_audio: bool = False
    size_bytes: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        return self.path.name

    @property
    def summary(self) -> str:
        bits = []
        if self.has_video and self.width:
            bits.append(f"{self.width}×{self.height}")
        if self.duration:
            bits.append(fmt_clock(self.duration))
        if self.vcodec:
            bits.append(self.vcodec)
        bits.append("有音轨" if self.has_audio else "无音轨")
        return " · ".join(bits)


def _usable(path: str | None) -> bool:
    """既接受绝对路径，也接受 PATH 里能解析到的命令名。"""
    if not path:
        return False
    return Path(path).is_file() or shutil.which(path) is not None


def probe(
    ffprobe_path: str | None,
    media: str | Path,
    ffmpeg_path: str | None = None,
) -> MediaInfo:
    """优先用 ffprobe；没有 ffprobe 时退回解析 `ffmpeg -i` 的输出。"""
    info = MediaInfo(path=Path(media))
    if _usable(ffprobe_path):
        return _probe_with_ffprobe(str(ffprobe_path), info)
    if _usable(ffmpeg_path):
        return _probe_with_ffmpeg(str(ffmpeg_path), info)
    info.warnings.append("未找到 ffprobe 或 ffmpeg，无法读取媒体信息")
    return info


def _probe_with_ffprobe(ffprobe_path: str, info: MediaInfo) -> MediaInfo:
    cmd = [
        ffprobe_path,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(info.path),
    ]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        info.warnings.append(f"ffprobe 调用失败：{exc}")
        return info

    if res.returncode != 0:
        info.warnings.append((res.stderr or "ffprobe 无法解析该文件").strip()[:400])
        return info

    try:
        data = json.loads(res.stdout or "{}")
    except ValueError:
        info.warnings.append("ffprobe 输出无法解析")
        return info

    fmt = data.get("format") or {}
    try:
        info.duration = float(fmt.get("duration") or 0.0)
    except (TypeError, ValueError):
        info.duration = 0.0
    try:
        info.size_bytes = int(fmt.get("size") or 0)
    except (TypeError, ValueError):
        info.size_bytes = 0

    for stream in data.get("streams") or []:
        kind = stream.get("codec_type")
        if kind == "video" and not info.has_video:
            info.has_video = True
            info.width = int(stream.get("width") or 0)
            info.height = int(stream.get("height") or 0)
            info.vcodec = str(stream.get("codec_name") or "")
            info.fps = _parse_rate(stream.get("avg_frame_rate") or stream.get("r_frame_rate"))
            if not info.duration:
                info.duration = _to_float(stream.get("duration"))
        elif kind == "audio" and not info.has_audio:
            info.has_audio = True
            info.acodec = str(stream.get("codec_name") or "")
            if not info.duration:
                info.duration = _to_float(stream.get("duration"))

    if not info.has_video and not info.has_audio:
        info.warnings.append("文件中没有可用的音视频流")
    return info


_RE_DURATION = re.compile(r"Duration:\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)")
_RE_VIDEO = re.compile(r"Video:\s*([A-Za-z0-9_]+).*?,\s*(\d{2,6})x(\d{2,6})")
_RE_AUDIO = re.compile(r"Audio:\s*([A-Za-z0-9_]+)")
_RE_FPS = re.compile(r"(\d+(?:\.\d+)?)\s*fps")


def _probe_with_ffmpeg(ffmpeg_path: str, info: MediaInfo) -> MediaInfo:
    """没有 ffprobe 时的兜底：解析 `ffmpeg -i` 打印到 stderr 的流信息。"""
    try:
        res = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-nostdin", "-i", str(info.path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        info.warnings.append(f"ffmpeg 探测失败：{exc}")
        return info

    text = res.stderr or ""
    match = _RE_DURATION.search(text)
    if match:
        hours, minutes, seconds = (
            int(match.group(1)),
            int(match.group(2)),
            float(match.group(3)),
        )
        info.duration = hours * 3600 + minutes * 60 + seconds

    for line in text.splitlines():
        if "Stream #" not in line:
            continue
        if "Video:" in line and not info.has_video:
            info.has_video = True
            video = _RE_VIDEO.search(line)
            if video:
                info.vcodec = video.group(1).lower()
                info.width = int(video.group(2))
                info.height = int(video.group(3))
            fps = _RE_FPS.search(line)
            if fps:
                info.fps = float(fps.group(1))
        elif "Audio:" in line and not info.has_audio:
            info.has_audio = True
            audio = _RE_AUDIO.search(line)
            if audio:
                info.acodec = audio.group(1).lower()

    try:
        info.size_bytes = info.path.stat().st_size
    except OSError:
        pass

    if not info.has_video and not info.has_audio:
        info.warnings.append("文件中没有可用的音视频流")
    return info


def _to_float(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _parse_rate(rate: str) -> float:
    if not rate or rate == "0/0":
        return 0.0
    if "/" in rate:
        num, _, den = rate.partition("/")
        try:
            n, d = float(num), float(den)
            return n / d if d else 0.0
        except ValueError:
            return 0.0
    return _to_float(rate)


# --------------------------------------------------------------------------
# 执行
# --------------------------------------------------------------------------
def run(
    cmd: list[str],
    total_seconds: float = 0.0,
    on_progress: Callable[[float, str, float], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[int, list[str]]:
    """同步执行 ffmpeg（须已带 -progress pipe:1），逐行解析 stdout。

    on_progress(percent, 已处理时间文本, 剩余秒数-1 表示未知)
    返回 (exit_code, stderr 末尾若干行)
    """
    try:
        proc = subprocess.Popen(cmd, **_POPEN_KW)  # type: ignore[arg-type]
    except OSError as exc:
        return -1, [f"无法启动 ffmpeg：{exc}"]

    err_lines: list[str] = []

    def pump_stderr() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            line = line.rstrip()
            if not line:
                continue
            err_lines.append(line)
            if len(err_lines) > 500:
                del err_lines[:100]
            if on_log:
                on_log(line)

    reader = threading.Thread(target=pump_stderr, daemon=True)
    reader.start()

    cancelled = False
    out_time = 0.0
    speed = 0.0

    assert proc.stdout is not None
    for raw in proc.stdout:
        if is_cancelled and is_cancelled():
            cancelled = True
            break
        key, _, value = raw.strip().partition("=")
        if key in ("out_time_us", "out_time_ms"):
            try:
                out_time = int(value) / 1_000_000.0
            except ValueError:
                pass
        elif key == "out_time" and out_time <= 0:
            out_time = parse_clock(value)
        elif key == "speed":
            speed = _to_float(value.rstrip("x"))
        elif key == "progress":
            if on_progress:
                pct = (out_time / total_seconds * 100.0) if total_seconds > 0 else 0.0
                eta = -1.0
                if speed > 0 and total_seconds > 0:
                    eta = max(0.0, (total_seconds - out_time) / speed)
                on_progress(min(100.0, pct), fmt_clock(out_time), eta)

    if cancelled:
        _terminate(proc)
        reader.join(timeout=1.0)
        if on_progress:
            on_progress(0.0, "", -1.0)
        return -2, err_lines

    code = proc.wait()
    reader.join(timeout=2.0)
    return code, err_lines


def _terminate(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


def extract_frame(
    ffmpeg_path: str,
    media: str | Path,
    at_seconds: float,
    out_png: str | Path,
    target_width: int = 640,
) -> bool:
    """抽单帧存为 png，用于预览。失败不影响主流程。"""
    cmd = [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-ss",
        f"{max(0.0, at_seconds):.3f}",
        "-i",
        str(media),
        "-frames:v",
        "1",
        "-vf",
        f"scale={target_width}:-2",
        "-y",
        str(out_png),
    ]
    try:
        res = subprocess.run(
            cmd, capture_output=True, timeout=25, creationflags=NO_WINDOW
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return res.returncode == 0 and Path(out_png).is_file()


# --------------------------------------------------------------------------
# 时间格式化
# --------------------------------------------------------------------------
def fmt_clock(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def parse_clock(text: str) -> float:
    """接受 '90'、'1:30'、'00:01:30.5' 等写法；非法输入返回 0.0。"""
    text = (text or "").strip()
    if not text:
        return 0.0
    try:
        if ":" not in text:
            return float(text)
        parts = text.split(":")
        total = 0.0
        for part in parts:
            total = total * 60 + float(part or 0)
        return total
    except ValueError:
        return 0.0


_CLOCK_RE = re.compile(r"^\d+(?::\d{1,2}){0,2}(?:\.\d+)?$")


def parse_clock_strict(text: str) -> float | None:
    """严格解析；格式非法返回 None，避免把垃圾输入静默当成 0。"""
    text = (text or "").strip()
    if not _CLOCK_RE.match(text):
        return None
    return parse_clock(text)
