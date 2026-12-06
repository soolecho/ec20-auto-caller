"""
配置文件管理
把界面设置存成 JSON, 下次启动自动载入。
路径: %APPDATA%\\EC20_Caller\\config.json (打包成 exe 后也能写)
"""

import json
import os
from pathlib import Path
from typing import Any, Dict


class Config:
    DEFAULTS: Dict[str, Any] = {
        "port": "",
        "audio_device_name": "",
        "audio_device_index": None,
        "audio_path": "",
        "call_duration": 30,
        "dial_delay": 3.0,
        "ring_timeout": 40,
        "loop_audio": True,
    }

    def __init__(self, app_name: str = "EC20_Caller"):
        base = os.getenv("APPDATA") or str(Path.home())
        self.dir = Path(base) / app_name
        self.path = self.dir / "config.json"
        self.data: Dict[str, Any] = dict(self.DEFAULTS)

    def load(self) -> Dict[str, Any]:
        """载入配置, 缺失的字段用默认值补齐。"""
        try:
            if self.path.exists():
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    loaded.pop("numbers", None)   # 号码列表不再持久化
                    self.data.update(loaded)
        except Exception:
            pass
        return self.data

    def save(self, data: Dict[str, Any]) -> bool:
        """保存配置。成功返回 True。"""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            merged = dict(self.data)
            merged.update(data)
            self.path.write_text(
                json.dumps(merged, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.data = merged
            return True
        except Exception:
            return False
