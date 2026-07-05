"""
发散轮（divergence phase）节点实现。
新设计：启航轮（第1轮）跳过深挖，深挖轮（第2轮+）先深挖再结构化输出。
"""
import asyncio
import logging
import uuid
from typing import Any, Dict

from config import AppConfig
from engine.state import BrainStormState
from models.session import ProposedConclusion

from .utils import _now, _parse_agents_div, _parse_config, _debug_step_gate
from .diverge_helpers import (
    _build_kg_tree_text,
    _calculate_acd,
    _call_deep_dive_agent,
    _assemble_deep_dives,
    _call_diverge_agent,
    _assemble_diverge_speeches,
    _diverge_host_extract_executor,
)

logger = logging.getLogger(__name__)


def make_diverge_round_start_node(ws_hub):
    """发散轮回合开始：递增 div_round，广播 round_start 事件。
    路由到 deep_dive（第2轮+）或 agent_speak（第1轮）。"""

    async def diverge_round_start(state: BrainStormState) -> Dict[str, Any]:
        config_data = state.get("config", {})
        max_div_rounds = config_data.get("max_div_rounds", 3)
        max_raw_ideas = config_data.get("max_raw_ideas", 20)

        div_round = state.get("div_round", 0)
        kg_node_count = state.get("kg_node_count", 0)
        no_new_ideas_streak = state.get("no_new_ideas_streak", 0)

        should_stop = (
            div_round >= max_div_rounds
            or kg_node_count >= max_raw_ideas
            or no_new_ideas_streak >= 2
        )
        if should_stop:
            logger.info(
                f"[diverge_round_start] Termination condition already met "
                f"(div_round={div_round}, kg_nodes={kg_node_count}, streak={no_new_ideas_streak}), "
                f"skipping to convergence"
            )
            return {"phase": "convergence"}

        div_round = div_round + 1

        baseline_mode = config_data.get("baseline_mode", False)
        strategy = "diverge"
        acd = 0.0
        if not baseline_mode and div_round >= 2:
            acd = _calculate_acd(state)
            node_threshold = AppConfig.ACD_NODE_THRESHOLD
            depth_threshold = AppConfig.ACD_DEPTH_THRESHOLD
            if kg_node_count >= node_threshold and acd < depth_threshold:
                strategy = "deep_cultivate"
            logger.info(
                f"[diverge_round_start] Round {div_round}: "
                f"nodes={kg_node_count}, ACD={acd:.2f}, strategy={strategy}"
            )

        await ws_hub.broadcast({
            "type": "round_start",
            "data": {
                "mode": "divergence",
                "div_round": div_round,
                "round": div_round,
                "strategy": strategy,
                "acd": round(acd, 2),
            },
        })
        return {"div_round": div_round, "div_strategy": strategy}

    return diverge_round_start


def route_diverge_round(state: BrainStormState) -> str:
    """路由发散轮下一步：
    - baseline 模式：所有轮次直达 agent_speak（跳过 deep_dive）
    - 正常模式：启航轮（div_round == 1）直达 agent_speak；深挖轮（div_round >= 2）先 deep_dive"""
    config_data = state.get("config", {})
    if config_data.get("baseline_mode", False):
        return "diverge_agent_speak"
    div_round = state.get("div_round", 1)
    if div_round <= 1:
        return "diverge_agent_speak"
    return "diverge_deep_dive"


# ── 深挖节点（第2轮+）──────────────────────────────────────────────────


async def _diverge_deep_dive_executor(state, llm_service, ws_hub, log_service, kg_service):
    """深挖阶段：各 Agent 并行选择 KG 节点进行深挖。"""
    agents = _parse_agents_div(state)
    div_round = state.get("div_round", 1)
    strategy = state.get("div_strategy", "diverge")

    kg_tree_text = _build_kg_tree_text(kg_service)

    results = await asyncio.gather(*[
        _call_deep_dive_agent(
            state, llm_service, ws_hub, log_service, a, div_round,
            kg_tree_text, kg_service=kg_service,
            strategy=strategy,
        )
        for a in agents
    ])

    return _assemble_deep_dives(results, state)


def make_diverge_deep_dive_node(llm_service, ws_hub, log_service, kg_service):
    """深挖节点：各 Agent 从知识图谱中选择节点进行深挖，广播为 think 气泡。"""

    async def diverge_deep_dive(state: BrainStormState) -> Dict[str, Any]:
        return await _diverge_deep_dive_executor(
            state, llm_service, ws_hub, log_service, kg_service
        )

    return diverge_deep_dive


# ── 结构化输出节点（所有轮次）─────────────────────────────────────────


async def _diverge_speak_executor(state, llm_service, ws_hub, log_service, kg_service=None):
    agents = _parse_agents_div(state)
    div_round = state.get("div_round", 1)
    config_data = state.get("config", {})
    baseline_mode = config_data.get("baseline_mode", False)

    if baseline_mode:
        # baseline 模式：固定最多3个，不区分策略/启航轮
        strategy = "diverge"
        is_launch_round = False
        max_orig, max_deriv = 3, 3  # 不区分类型，总共最多3个
    else:
        is_launch_round = div_round <= 1
        strategy = state.get("div_strategy", "diverge")
        if is_launch_round:
            max_orig, max_deriv = 3, 0  # 启航轮固定
        elif strategy == "deep_cultivate":
            max_orig = config_data.get("deep_cultivate_max_original", 1)
            max_deriv = config_data.get("deep_cultivate_max_derivative", 2)
        else:
            max_orig = config_data.get("diverge_max_original", 2)
            max_deriv = config_data.get("diverge_max_derivative", 1)

    # baseline 模式下所有轮次都传入 KG tree
    kg_tree_text = ""
    if baseline_mode:
        if kg_service:
            kg_tree_text = _build_kg_tree_text(kg_service)
    elif not is_launch_round and kg_service:
        kg_tree_text = _build_kg_tree_text(kg_service)

    deep_dives = state.get("_current_round_deep_dives", [])
    dive_map = {d["agent_id"]: d for d in deep_dives}

    results = await asyncio.gather(*[
        _call_diverge_agent(
            state, llm_service, ws_hub, log_service, a, div_round,
            deep_dive_text=dive_map.get(a.id, {}).get("content", ""),
            is_launch_round=is_launch_round,
            strategy=strategy,
            kg_tree_text=kg_tree_text,
            max_original=max_orig,
            max_derivative=max_deriv,
        )
        for a in agents
    ])

    return _assemble_diverge_speeches(results, agents, state, div_round)


def make_diverge_agent_speak_node(llm_service, ws_hub, log_service, cfg, kg_service=None):
    """发散轮 Agent 发言节点：通过 function calling 提交结构化观点。
    启航轮：1个原创；深挖轮：1原创+1衍生。"""

    async def diverge_speak(state: BrainStormState) -> Dict[str, Any]:
        return await _diverge_speak_executor(
            state, llm_service, ws_hub, log_service, kg_service
        )

    return diverge_speak


# ── 主持人提炼节点 ─────────────────────────────────────────────────────


def make_diverge_host_extract_node(llm_service, kg_service, ws_hub, log_service, merger, cfg):
    """主持人提炼：两阶段流水线（去重 + 图谱构建）"""

    async def diverge_host_extract(state: BrainStormState) -> Dict[str, Any]:
        return await _diverge_host_extract_executor(
            state, llm_service, kg_service, ws_hub, log_service, merger, cfg
        )

    return diverge_host_extract


# ── 去重节点 ────────────────────────────────────────────────────────────


def make_diverge_dedup_node(llm_service, cfg, merger):
    """发散轮去重节点：对本轮新论点进行语义去重"""

    async def diverge_dedup(state: BrainStormState) -> Dict[str, Any]:
        current_speeches = state.get("current_speeches", [])
        sorted_topics = list(state.get("sorted_topics", []))
        div_round = state.get("div_round", 1)
        config = _parse_config(state)
        threshold = config.conclusion_similarity_threshold

        new_ideas = [s.get("content", "") for s in current_speeches if s.get("content")]

        if not new_ideas:
            return {
                "no_new_ideas_streak": state.get("no_new_ideas_streak", 0) + 1,
                "current_speeches": [],
            }

        existing_labels = set()
        for t in sorted_topics:
            if isinstance(t, dict):
                existing_labels.add(t.get("label", ""))
            else:
                existing_labels.add(str(t))

        proposed = []
        for i, idea in enumerate(new_ideas):
            proposed.append(ProposedConclusion(
                agent_id=current_speeches[i].get("agent_id", f"agent_{i}"),
                agent_name=current_speeches[i].get("agent_name", ""),
                text=idea,
                round=div_round,
            ))

        merged = await merger.merge_async(proposed, threshold=threshold)

        added_count = 0
        for m in merged:
            if m.text not in existing_labels:
                topic_entry = {
                    "id": f"topic_{uuid.uuid4().hex[:8]}",
                    "label": m.text,
                    "source_agents": m.source_agent_ids,
                    "div_round": div_round,
                    "created_at": _now(),
                }
                sorted_topics.append(topic_entry)
                added_count += 1

        no_new_ideas_streak = 0 if added_count > 0 else state.get("no_new_ideas_streak", 0) + 1

        return {
            "sorted_topics": sorted_topics,
            "no_new_ideas_streak": no_new_ideas_streak,
            "current_speeches": [],
        }

    return diverge_dedup


# ── 回合结束节点 ────────────────────────────────────────────────────────


def make_diverge_round_end_node(ws_hub=None, get_step_event=None, kg_service=None):
    """发散轮回合结束：检查终止条件，路由到下一轮或收敛阶段。"""

    async def diverge_round_end(state: BrainStormState) -> Dict[str, Any]:
        config_data = state.get("config", {})
        max_div_rounds = config_data.get("max_div_rounds", 3)
        max_raw_ideas = config_data.get("max_raw_ideas", 20)

        div_round = state.get("div_round", 0)
        kg_node_count = state.get("kg_node_count", 0)
        no_new_ideas_streak = state.get("no_new_ideas_streak", 0)

        should_stop = (
            div_round >= max_div_rounds
            or kg_node_count >= max_raw_ideas
            or no_new_ideas_streak >= 2
        )

        if ws_hub is not None:
            await _debug_step_gate(
                state, ws_hub, get_step_event,
                label=f"diverge_round_{div_round}",
            )

        result: Dict[str, Any] = {}
        if should_stop:
            result["phase"] = "convergence"
        return result

    return diverge_round_end
