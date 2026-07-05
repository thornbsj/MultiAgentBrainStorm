"""Shared mutable state and accessor functions for the session package."""
import asyncio
import logging

from fastapi import HTTPException

from services.brainstorm_runner import SessionHooks

logger = logging.getLogger(__name__)

# 全局会话状态（简单单例，生产可用Redis等替代）
_session_state = {
    "status": "idle",  # idle | running | paused | done
    "session_id": None,
    "config": None,
    "current_round": 0,
    "current_mode": "diverge",
    "task": None,
    # ── 两阶段流程扩展字段 ──
    "phase": "divergence",           # divergence | convergence | done
    "current_macro_index": 0,
    "current_micro_round": 0,
    "sorted_topics": [],
}

_pause_event = asyncio.Event()
_pause_event.set()  # 默认不暂停

# 用于发散轮→标准轮过渡时的用户确认同步
confirm_events: dict[str, asyncio.Event] = {}


def get_confirm_event(session_id: str) -> asyncio.Event:
    """获取或创建指定会话的确认事件"""
    if session_id not in confirm_events:
        confirm_events[session_id] = asyncio.Event()
    return confirm_events[session_id]


# 临时存储用户确认的论点数据和指导语，供 review_topics 节点读取
confirmed_topics_store: dict[str, dict] = {}


def get_confirmed_topics(session_id: str) -> dict:
    """获取并清除用户确认的论点数据（返回 {topics: list, conv_guidance: str}）"""
    return confirmed_topics_store.pop(session_id, {})


# 用于调试模式下每轮结束后的暂停同步
step_events: dict[str, asyncio.Event] = {}


def get_step_event(session_id: str) -> asyncio.Event:
    """获取或创建指定会话的调试步进事件"""
    if session_id not in step_events:
        step_events[session_id] = asyncio.Event()
    return step_events[session_id]


def clear_step_event(session_id: str):
    """清除指定会话的调试步进事件"""
    step_events.pop(session_id, None)


# 用于保存 LangGraph 运行时的完整状态（供快照保存使用）
# 在 _debug_step_gate 暂停时和 ainvoke 结束后更新
latest_graph_state: dict[str, dict] = {}


def update_graph_state(session_id: str, state: dict):
    """更新指定会话的最新 LangGraph 状态"""
    latest_graph_state[session_id] = state


def get_graph_state(session_id: str) -> dict | None:
    """获取指定会话的最新 LangGraph 状态"""
    return latest_graph_state.get(session_id)


def clear_graph_state(session_id: str):
    """清除指定会话的 LangGraph 状态缓存"""
    latest_graph_state.pop(session_id, None)


def cleanup_session_global_state(session_id: str):
    """清理指定会话的所有全局状态（用于会话结束或重置时）"""
    confirm_events.pop(session_id, None)
    step_events.pop(session_id, None)
    confirmed_topics_store.pop(session_id, None)
    latest_graph_state.pop(session_id, None)
    session_states.pop(session_id, None)


def _validate_agent_dimension_keys(eval_dimensions: list, agents_conv_data: list) -> None:
    """
    校验标准轮 Agent 的 eval_dimension_keys 是否与当前评价维度匹配。
    不匹配时抛出 HTTPException(400)。
    """
    if not eval_dimensions:
        return
    current_dim_keys = {d.key if hasattr(d, 'key') else d.get('key', '') for d in eval_dimensions}
    if not current_dim_keys:
        return

    for agent_data in agents_conv_data:
        agent_keys = agent_data.get('eval_dimension_keys', []) or []
        if not agent_keys:
            continue
        agent_name = agent_data.get('name', agent_data.get('id', '?'))
        invalid_keys = [k for k in agent_keys if k not in current_dim_keys]
        valid_keys = [k for k in agent_keys if k in current_dim_keys]
        if not valid_keys:
            raise HTTPException(
                status_code=400,
                detail=f"Agent「{agent_name}」配置的评价维度({', '.join(agent_keys)})"
                       f"在当前评分维度中均不存在，请调整配置"
            )
        if invalid_keys:
            logger.warning(
                f"Agent「{agent_name}」配置了当前评价维度以外的维度: "
                f"{', '.join(invalid_keys)}，这些维度将被忽略"
            )


# 用于跨节点通信的会话状态存储（如 confirm-topics 等）
session_states: dict[str, dict] = {}

# ── 统一控制端点 ──────────────────────────────────────────────────────────

_PHASE_ORDER = ["divergence", "convergence", "done"]

# ── 强制阶段跳转机制 ──────────────────────────────────────────────────────
# 当用户通过 API 点击「强制下一阶段」时，设置此变量。
# 路由函数在每次条件分支时检查它，优先于正常逻辑。
_forced_phase: str | None = None


def set_forced_phase(phase: str) -> None:
    global _forced_phase
    _forced_phase = phase


def clear_forced_phase() -> None:
    global _forced_phase
    _forced_phase = None


def get_forced_phase() -> str | None:
    return _forced_phase


def _get_hooks() -> SessionHooks:
    """Bundle global-state references for BrainstormRunner."""
    return SessionHooks(
        clear_step_event=clear_step_event,
        update_graph_state=update_graph_state,
        cleanup_session_global_state=cleanup_session_global_state,
        get_confirm_event=get_confirm_event,
        confirm_events=confirm_events,
        step_events=step_events,
        confirmed_topics_store=confirmed_topics_store,
        session_states=session_states,
    )
