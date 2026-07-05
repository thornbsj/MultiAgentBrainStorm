"""单 Session 锁管理 + 后台任务跟踪"""
import asyncio
import logging
import uuid

logger = logging.getLogger(__name__)

_current_session_id: str | None = None
_background_task: asyncio.Task | None = None
_captured_state: dict = {}
_last_node_count: dict[str, int] = {}

_DEFAULT_SETTINGS = {
    "max_div_rounds": 2,
    "max_raw_ideas": 20,
    "working_memory_window": 3,
    "conclusion_similarity_threshold": 0.85,
    "diverge_max_original": 2,
    "diverge_max_derivative": 1,
    "deep_cultivate_max_derivative": 2,
    "deep_cultivate_max_original": 1,
}

_SETTINGS_VALIDATORS = {
    "max_div_rounds": lambda v: isinstance(v, int) and 1 <= v <= 5,
    "max_raw_ideas": lambda v: isinstance(v, int) and 1 <= v <= 100,
    "working_memory_window": lambda v: isinstance(v, int) and 1 <= v <= 10,
    "conclusion_similarity_threshold": lambda v: isinstance(v, (int, float)) and 0.0 <= v <= 1.0,
    "diverge_max_original": lambda v: isinstance(v, int) and 0 <= v <= 10,
    "diverge_max_derivative": lambda v: isinstance(v, int) and 0 <= v <= 10,
    "deep_cultivate_max_derivative": lambda v: isinstance(v, int) and 0 <= v <= 10,
    "deep_cultivate_max_original": lambda v: isinstance(v, int) and 0 <= v <= 10,
}

_mcp_settings: dict = dict(_DEFAULT_SETTINGS)


def get_mcp_settings() -> dict:
    return dict(_mcp_settings)


def update_mcp_settings(updates: dict) -> list[str]:
    """更新设置，返回错误列表（空列表表示成功）"""
    errors = []
    for key, value in updates.items():
        if key not in _DEFAULT_SETTINGS:
            errors.append(f"未知设置项: {key}")
            continue
        validator = _SETTINGS_VALIDATORS.get(key)
        if validator and not validator(value):
            errors.append(f"设置项 {key} 值不合法: {value}")
    if errors:
        return errors
    _mcp_settings.update(updates)
    return []


def reset_mcp_settings():
    global _mcp_settings
    _mcp_settings = dict(_DEFAULT_SETTINGS)


async def acquire_session() -> str | None:
    """尝试获取 Session 锁，返回 session_id 或 None（已被占用）"""
    global _current_session_id
    if _current_session_id is not None:
        return None
    _current_session_id = str(uuid.uuid4())
    return _current_session_id


def release_session():
    """释放 Session 锁并清理后台任务状态"""
    global _current_session_id, _background_task
    _current_session_id = None
    _background_task = None
    _captured_state.clear()


def get_current_session_id() -> str | None:
    return _current_session_id


def set_background_task(task: asyncio.Task):
    """记录后台任务引用"""
    global _background_task
    _background_task = task


def get_background_task() -> asyncio.Task | None:
    return _background_task


def get_captured_state() -> dict:
    return _captured_state


def get_last_node_count(session_id: str) -> int:
    return _last_node_count.get(session_id, 0)


def set_last_node_count(session_id: str, count: int):
    _last_node_count[session_id] = count


def cleanup_last_node_count(session_id: str):
    _last_node_count.pop(session_id, None)


_preparation_state: dict = {}


def get_preparation_state() -> dict:
    return dict(_preparation_state)


def set_preparation_state(key: str, value):
    _preparation_state[key] = value


def clear_preparation_state():
    _preparation_state.clear()
