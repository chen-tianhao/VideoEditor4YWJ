"""核心层自检：探测 + 五种操作的命令构造 + 真实执行一遍。

运行：python tests/test_core.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import ffmpeg, ops  # noqa: E402

SAMPLE = ROOT / ".runtime" / "sample.mp4"
OUTDIR = ROOT / ".runtime" / "out"


def make_sample() -> None:
    if SAMPLE.exists():
        return
    SAMPLE.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", str(SAMPLE),
        ],
        check=True,
    )


def main() -> int:
    make_sample()
    OUTDIR.mkdir(parents=True, exist_ok=True)

    found = ffmpeg.autodetect()
    assert found, "未找到 ffmpeg"
    ffmpeg_path, ffprobe_path = found
    print(f"ffmpeg  : {ffmpeg_path}")
    print(f"版本    : {ffmpeg.verify(ffmpeg_path)}")

    info = ffmpeg.probe(ffprobe_path, SAMPLE)
    print(f"探测    : {info.summary} | fps={info.fps:.2f} | audio={info.acodec}")
    assert info.has_video and info.has_audio, "样本应同时含音视频"
    assert 5.5 < info.duration < 6.5, f"时长异常 {info.duration}"

    cases = [
        ("trim 拷贝", ops.OpParams(op="trim", start=1.0, duration=2.0, exact=False)),
        ("trim 精确", ops.OpParams(op="trim", start=1.0, duration=2.0, exact=True)),
        ("仅视频", ops.OpParams(op="video")),
        ("仅音频", ops.OpParams(op="audio")),
        ("变速 2x", ops.OpParams(op="speed", speed=2.0)),
        ("变速 4x", ops.OpParams(op="speed", speed=4.0)),
        ("裁剪", ops.OpParams(op="crop", crop_w=320, crop_h=180, crop_x=100, crop_y=60)),
    ]

    failures = 0
    for label, params in cases:
        err = ops.validate(params, info)
        if err:
            print(f"[FAIL] {label}: 校验未通过 {err}")
            failures += 1
            continue
        dst = ops.suggest_output(SAMPLE, params, info, OUTDIR)
        cmd = ops.build(ffmpeg_path, SAMPLE, dst, params, info)
        result = subprocess.run(cmd.argv, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if result.returncode != 0:
            print(f"[FAIL] {label}: {(result.stderr or '').strip()[:200]}")
            failures += 1
            continue
        out_info = ffmpeg.probe(ffprobe_path, dst)
        print(
            f"[OK]   {label:<9} -> {dst.name:<28} "
            f"时长 {out_info.duration:.2f}s  "
            f"{out_info.width}x{out_info.height}  "
            f"音轨={'有' if out_info.has_audio else '无'}  "
            f"({dst.stat().st_size // 1024} KB)"
        )

    if not failures:
        print("\n全部通过。")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
