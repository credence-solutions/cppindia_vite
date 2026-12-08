import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.settings import get_settings

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def _deep_merge(base: dict, overlay: dict) -> dict:
    out = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Config:
    def __init__(self, data: dict):
        self._data = data

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node


@lru_cache
def get_config() -> Config:
    data = json.loads((CONFIG_DIR / "default.json").read_text())
    if get_settings().environment == "test":
        data = _deep_merge(data, json.loads((CONFIG_DIR / "test.json").read_text()))
    return Config(data)
