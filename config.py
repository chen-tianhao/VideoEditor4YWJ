"""本地配置持久化：ffmpeg 路径、上次操作、输出目录、窗口尺寸。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_NAME = "VideoEditor4YWJ"

DEFAULTS: dict[str, Any] = {
    "ffmpeg": "",
    "ffprobe": "",
    "last_op": "trim",
    "output_dir": "",
    "window_size": [1100, 780],
    "window_pos": [],
}


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / APP_NAME


def config_path() -> Path:
    return config_dir() / "config.json"


class Config:
    """极简键值配置；写入失败不抛异常，避免影响主流程。"""

    def __init__(self) -> None:
        self._data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        p = config_path()
        if not p.exists():
            return
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            for k, v in raw.items():
                if k in DEFAULTS:
                    self._data[k] = v

    def save(self) -> None:
        try:
            config_dir().mkdir(parents=True, exist_ok=True)
            tmp = config_path().with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(config_path())
        except OSError:
            pass

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
