"""CLI 内部数据模型和配置"""

import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class CLIMode(Enum):
    DEBUG = "debug"       # 逐步调试模式
    WATCH = "watch"       # 只读观察模式


@dataclass
class CLIConfig:
    host: str = "localhost"
    port: int = int(os.environ.get("BACKEND_PORT", "8001"))
    mode: CLIMode = CLIMode.DEBUG
    topic: Optional[str] = None
    topic_description: Optional[str] = None
    warm_start_anchors: Optional[str] = None
    attach: bool = False
    no_color: bool = False
    auto_mode: bool = False
    enable_explicit_cache: bool = True

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def ws_url(self) -> str:
        return f"ws://{self.host}:{self.port}/ws/brainstorm"


@dataclass
class SessionInfo:
    session_id: str = ""
    status: str = "idle"
    phase: str = ""
    config: dict = field(default_factory=dict)
    current_macro_index: int = -1
    current_micro_round: int = 0
    sorted_topics: list = field(default_factory=list)
