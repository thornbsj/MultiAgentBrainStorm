"""评分维度持久化服务"""

import json
import os
from typing import List

from config import app_config
from models.session import EvalDimension, _default_eval_dimensions

EVAL_DIMENSIONS_PATH = os.path.join(app_config.DATA_DIR, "eval_dimensions.json")


def load_default_dimensions() -> List[EvalDimension]:
    """
    从持久化文件加载默认评分维度。
    文件不存在或解析失败时，回退到硬编码默认值。
    """
    if os.path.exists(EVAL_DIMENSIONS_PATH):
        try:
            with open(EVAL_DIMENSIONS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return [EvalDimension(**d) if isinstance(d, dict) else d for d in data]
        except (json.JSONDecodeError, Exception):
            pass
    return _default_eval_dimensions()


def save_default_dimensions(dimensions: List[EvalDimension]) -> None:
    """将评分维度持久化到 JSON 文件。"""
    os.makedirs(app_config.DATA_DIR, exist_ok=True)
    raw = [
        d.model_dump() if hasattr(d, "model_dump") else d.__dict__
        for d in dimensions
    ]
    with open(EVAL_DIMENSIONS_PATH, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)


def reset_default_dimensions() -> List[EvalDimension]:
    """重置为硬编码默认值并写入文件。"""
    defaults = _default_eval_dimensions()
    save_default_dimensions(defaults)
    return defaults
