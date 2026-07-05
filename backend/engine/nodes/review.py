"""
论点审查（review）节点实现 — 发散轮结束后等待用户确认。
"""
import logging
from typing import Any, Dict

from engine.state import BrainStormState

logger = logging.getLogger(__name__)


def _build_topics_for_review(sorted_topics) -> list:
    """Build topic detail list for frontend review display."""
    topics_for_review = []
    for t in sorted_topics:
        if isinstance(t, dict):
            topics_for_review.append({
                "id": t.get("id", ""),
                "label": t.get("label", ""),
                "source_agents": t.get("source_agents", []),
                "div_round": t.get("div_round", 0),
            })
        else:
            topics_for_review.append({
                "id": str(t), "label": str(t),
                "source_agents": [], "div_round": 0,
            })
    return topics_for_review


def _process_confirmed_topics(confirmed_data, sorted_topics, state) -> dict:
    """Process confirmed topics and build state update dict."""
    if isinstance(confirmed_data, dict):
        confirmed = confirmed_data.get("topics", [])
        conv_guidance = confirmed_data.get("conv_guidance", "")
    elif isinstance(confirmed_data, list):
        confirmed = confirmed_data
        conv_guidance = ""
    else:
        confirmed = []
        conv_guidance = ""

    # 防护：如果 confirmed 为空但原始论点非空，回退使用原始论点
    if not confirmed and sorted_topics:
        logger.warning(
            f"[review_topics] confirmed_topics_store 为空，回退使用原始 sorted_topics "
            f"({len(sorted_topics)} 个论点)"
        )
        confirmed = sorted_topics

    updates = {"waiting_for_confirmation": False, "confirmed_topics": []}
    if confirmed:
        updates["sorted_topics"] = confirmed
    if conv_guidance:
        config_data = dict(state.get("config", {}))
        config_data["conv_guidance"] = conv_guidance
        updates["config"] = config_data
        logger.info(f"[review_topics] conv_guidance 已写入 state: {conv_guidance[:50]}...")
    return updates


def make_review_topics_node(ws_hub, get_confirm_event, get_confirmed_topics):
    """创建用户审查论点节点 — 发散轮结束后暂停等待用户确认"""

    async def review_topics(state: BrainStormState) -> Dict[str, Any]:
        session_id = state.get("session_id", "")
        sorted_topics = state.get("sorted_topics", [])

        topics_for_review = _build_topics_for_review(sorted_topics)
        await ws_hub.broadcast_topics_review(session_id, topics_for_review)

        # 设置等待状态，保存完整状态到全局缓存
        from routers.session import update_graph_state
        state_with_waiting = dict(state)
        state_with_waiting["waiting_for_confirmation"] = True
        update_graph_state(session_id, state_with_waiting)

        # 等待用户确认
        event = get_confirm_event(session_id)
        event.clear()
        await event.wait()

        # 用户已确认，更新全局状态
        from routers.session import update_graph_state as _update_gs
        state_after_confirm = dict(state)
        state_after_confirm["waiting_for_confirmation"] = False
        _update_gs(session_id, state_after_confirm)

        confirmed_data = get_confirmed_topics(session_id)
        return _process_confirmed_topics(confirmed_data, sorted_topics, state)

    return review_topics
