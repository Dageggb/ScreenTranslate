# -*- coding: utf-8 -*-
"""配置：首次运行自动生成，你可以直接改 config.json。"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
CFG_PATH = BASE / "config.json"

DEFAULT = {
    "api_key": "",
    "base_url": "https://api.deepseek.com/v1",
    "model": "deepseek-flash",
    "target_lang": "简体中文",
    "hotkey": "ctrl+alt+t",
    "show_original": True,
    "extra_prompt": "",
    "ephemeral": False,        # True = 不在磁盘留下任何设置
    "clear_clipboard_sec": 0,
    "idle_unload_sec": 600,   # 空闲多少秒后释放模型内存  # >0 = 复制后多少秒清空剪贴板
}


def load() -> dict:
    if CFG_PATH.exists():
        try:
            data = json.loads(CFG_PATH.read_text(encoding="utf-8"))
            merged = dict(DEFAULT)
            merged.update(data or {})
            return merged
        except Exception:
            pass
    save(DEFAULT)
    return dict(DEFAULT)


def save(cfg: dict) -> None:
    """临时模式下不写盘（内存里改，退出即消失）。"""
    if cfg.get("ephemeral"):
        return
    CFG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
