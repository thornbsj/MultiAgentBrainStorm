"""
LangGraph各阶段节点实现 — 共享工具函数与初始化/完成节点。
"""
import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from engine.state import BrainStormState
from models.agent import AgentState
from models.graph_models import KnowledgeGraph
from models.session import SessionConfig

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now().isoformat()


def _parse_agents_div(state: BrainStormState) -> List[AgentState]:
    """解析发散轮 Agent"""
    return [AgentState(**a) for a in state["agents_div"]]


def _parse_agents_conv(state: BrainStormState) -> List[AgentState]:
    """解析标准轮 Agent"""
    return [AgentState(**a) for a in state["agents_conv"]]


def _parse_config(state: BrainStormState) -> SessionConfig:
    return SessionConfig(**state["config"])


def _parse_graph(state: BrainStormState) -> KnowledgeGraph:
    return KnowledgeGraph(**state["knowledge_graph"])


def _safe_parse_json(text: str) -> Optional[dict]:
    """安全解析JSON，支持被包裹在markdown代码块中的JSON"""
    text = text.strip()
    # 去除 markdown 代码块
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines).strip()
    # 尝试直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 尝试包裹为对象
    try:
        return json.loads("{" + text + "}")
    except json.JSONDecodeError:
        pass
    return None


async def _debug_step_gate(state: BrainStormState, ws_hub, get_step_event, label: str) -> None:
    """调试模式暂停闸：若 config.debug_mode 为 True，广播暂停并等待用户点击下一步。"""
    config_data = state.get("config", {})
    debug_mode = False
    if isinstance(config_data, dict):
        debug_mode = bool(config_data.get("debug_mode", False))
    if not debug_mode:
        return
    if get_step_event is None:
        return

    session_id = state.get("session_id", "")
    phase = state.get("phase", "")

    # 保存当前完整的 LangGraph 状态到全局缓存，供快照保存使用
    from routers.session import update_graph_state
    update_graph_state(session_id, dict(state))

    await ws_hub.broadcast({
        "type": "debug_step_pause",
        "data": {
            "session_id": session_id,
            "label": label,
            "phase": phase,
        },
    })

    try:
        event = get_step_event(session_id)
        event.clear()
        await event.wait()
        event.clear()
    except Exception as exc:
        logger.warning(f"_debug_step_gate wait failed for {session_id}: {exc}")

    await ws_hub.broadcast({
        "type": "debug_step_resume",
        "data": {"session_id": session_id, "label": label},
    })


# ════════════════════════════════════════════════════════════════════════════
# 1. phase_router 节点
# ════════════════════════════════════════════════════════════════════════════

def make_phase_router_node(ws_hub):
    """入口节点：初始化 phase（如未设置默认 divergence），广播 phase_change 事件"""

    async def phase_router(state: BrainStormState) -> Dict[str, Any]:
        phase = state.get("phase", "divergence")
        if not phase:
            phase = "divergence"
        await ws_hub.broadcast_phase_change(phase)
        return {"phase": phase}

    return phase_router


# ════════════════════════════════════════════════════════════════════════════
# 1.5 init_root_nodes 节点（根节点LLM自动生成）
# ════════════════════════════════════════════════════════════════════════════

def make_init_root_nodes_node(llm_service, kg_service, ws_hub, cfg):
    """会话初始化时，直接将用户主题作为种子节点（不再调用LLM拆解）"""

    async def init_root_nodes(state: BrainStormState) -> Dict[str, Any]:
        topic = state.get("topic", "")

        # 只在首次进入发散轮时执行（div_round == 0 且 sorted_topics 为空）
        if state.get("div_round", 0) > 0 or len(state.get("sorted_topics", [])) > 0:
            return {}

        root_id = "topic_root"

        # 广播根节点创建事件
        await ws_hub.broadcast_node_created(
            node_id=root_id,
            label=topic,
            parent_ids=[],
            created_by="system",
            description=f"头脑风暴主题：{topic}",
            node_type="topic"
        )

        # 直接将用户输入的主题作为种子节点
        new_topics = [{"id": root_id, "label": topic, "created_at": ""}]

        return {"sorted_topics": new_topics}

    return init_root_nodes


# ════════════════════════════════════════════════════════════════════════════
# session_done 节点
# ════════════════════════════════════════════════════════════════════════════

def make_session_done_node(ws_hub, persist_service):
    """会话完成节点：广播 session_complete，持久化最终状态"""

    async def session_done(state: BrainStormState) -> Dict[str, Any]:
        graph_nodes = [
            n for n in state.get("knowledge_graph", {}).get("nodes", [])
            if n.get("created_by", "") != "host"
        ]
        adopted = [v for v in graph_nodes if isinstance(v, dict) and v.get("is_discarded", True) is False]
        summary = f"会话完成。共{len(graph_nodes)}个论点，{len(adopted)}个被采纳。"

        await ws_hub.broadcast_session_complete(summary)

        # 持久化
        try:
            graph = _parse_graph(state)
            await persist_service.save_graph(graph)
        except Exception as e:
            logger.error(f"session_done persist failed: {e}")

        return {}

    return session_done
