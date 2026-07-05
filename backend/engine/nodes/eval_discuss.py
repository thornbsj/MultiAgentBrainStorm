"""
评估阶段 — 簇讨论和簇打分的节点实现。
"""
import asyncio
import logging
from typing import Any, Dict, List

from engine.eval_context import (
    build_cluster_discuss_context,
    build_cluster_scoring_context,
    build_cluster_scoring_tools,
    make_cluster_scoring_tool_executor,
)
from engine.state import BrainStormState
from models.agent import AgentState

from .utils import _now, _parse_agents_conv, _parse_config, _parse_graph
from .eval_helpers import (
    _get_current_cluster,
    _get_cluster_member_nodes,
    _build_cluster_relations_text,
    _build_representative_text,
    _build_dimension_history_text,
)

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════════════════
# 簇讨论
# ════════════════════════════════════════════════════════════════════════════

def _prepare_discuss_context(state, cfg):
    """Prepare cluster discussion context: parse state, build relations and representative text.

    Returns a context dict, or None if discussion should be skipped.
    """
    agents = _parse_agents_conv(state)
    graph = _parse_graph(state)
    config = _parse_config(state)

    cluster, idx, total = _get_current_cluster(state)
    if not cluster:
        return None

    member_ids = cluster.get("member_node_ids", [])
    cluster_label = cluster.get("abstract_label", "")
    cluster_node_id = cluster.get("cluster_node_id", "")
    member_nodes = _get_cluster_member_nodes(graph, member_ids)
    if not member_nodes:
        return None

    # 快照恢复
    existing = state.get("eval_cluster_speeches", [])
    if existing:
        logger.info(f"[eval_cluster_discuss] Skipping — {len(existing)} speeches already exist")
        return None

    # 构建父子关系文本
    cluster_node = next((n for n in graph.nodes if n.id == cluster_node_id), None)
    relations_text = _build_cluster_relations_text(cluster_node, member_nodes)

    # 构建代表性节点文本
    rep_nodes = state.get("eval_representative_nodes", [])
    representative_text = _build_representative_text(rep_nodes)

    conv_guidance = getattr(config, 'conv_guidance', '')
    dimensions = getattr(config, 'eval_dimensions', [])

    return {
        "agents": agents,
        "member_nodes": member_nodes,
        "cluster_label": cluster_label,
        "cluster_node_id": cluster_node_id,
        "relations_text": relations_text,
        "representative_text": representative_text,
        "conv_guidance": conv_guidance,
        "dimensions": dimensions,
    }


async def _run_agent_discussion(agent, agent_count, member_nodes, cluster_label,
                                 cluster_node_id, relations_text, representative_text,
                                 conv_guidance, dimensions,
                                 llm_service, ws_hub, log_service, cfg) -> Dict[str, Any]:
    """Run a single agent's cluster discussion: call LLM, broadcast, log."""
    from config import parse_thinking_answer
    try:
        # 确定这Agent负责的维度
        agent_dims, agent_dim_keys = _resolve_agent_dimensions(agent, dimensions)

        messages = build_cluster_discuss_context(
            cluster_label=cluster_label,
            cluster_nodes=member_nodes,
            cluster_relations_text=relations_text,
            representative_text=representative_text,
            agent_state=agent,
            cfg=cfg,
            dimensions=agent_dims,
            conv_guidance=conv_guidance,
            agent_count=agent_count,
        )
        content = await llm_service.chat(
            messages, agent.llm_params,
            caller=f"eval_cluster_discuss:{agent.id}:{cluster_node_id}",
        )

        thinking, answer = parse_thinking_answer(content)

        await ws_hub.broadcast({
            "type": "agent_action",
            "data": {
                "agent_id": agent.id,
                "agent_name": agent.name,
                "avatar": agent.avatar_url,
                "action": "eval_cluster_discuss",
                "content": answer,
                "thinking": thinking or "",
                "round": 0,
                "timestamp": _now(),
            },
        })
        await log_service.log_action(agent.id, "eval_cluster_discuss", answer[:100], 0)

        return {
            "agent_id": agent.id,
            "agent_name": agent.name,
            "content": content,
            "answer": answer,
            "thinking": thinking,
            "dimensions": agent_dim_keys,
            "round": 0,
            "timestamp": _now(),
        }
    except Exception as e:
        logger.error(f"eval_cluster_discuss failed for {agent.id}: {e}")
        return {
            "agent_id": agent.id,
            "agent_name": agent.name,
            "content": f"[讨论失败: {e}]",
            "answer": f"[讨论失败: {e}]",
            "thinking": "",
            "dimensions": [],
            "round": 0,
            "timestamp": _now(),
        }


def make_eval_cluster_discuss_node(llm_service, ws_hub, log_service, cfg):
    """簇批量讨论（ReAct模式，并行）"""

    async def eval_cluster_discuss(state: BrainStormState) -> Dict[str, Any]:
        ctx = _prepare_discuss_context(state, cfg)
        if ctx is None:
            return {}

        results = await asyncio.gather(*[
            _run_agent_discussion(
                agent=a,
                agent_count=len(ctx["agents"]),
                member_nodes=ctx["member_nodes"],
                cluster_label=ctx["cluster_label"],
                cluster_node_id=ctx["cluster_node_id"],
                relations_text=ctx["relations_text"],
                representative_text=ctx["representative_text"],
                conv_guidance=ctx["conv_guidance"],
                dimensions=ctx["dimensions"],
                llm_service=llm_service,
                ws_hub=ws_hub,
                log_service=log_service,
                cfg=cfg,
            )
            for a in ctx["agents"]
        ])
        return {
            "eval_cluster_speeches": list(results),
        }

    return eval_cluster_discuss


# ════════════════════════════════════════════════════════════════════════════
# 簇打分
# ════════════════════════════════════════════════════════════════════════════

def _prepare_scoring_context(state, cfg):
    """Prepare cluster scoring context: parse state, build representative text and dimension history.

    Returns a context dict, or None if scoring should be skipped.
    """
    agents = _parse_agents_conv(state)
    graph = _parse_graph(state)
    config = _parse_config(state)

    cluster, idx, total = _get_current_cluster(state)
    if not cluster:
        return None

    member_ids = cluster.get("member_node_ids", [])
    cluster_label = cluster.get("abstract_label", "")
    cluster_node_id = cluster.get("cluster_node_id", "")
    member_nodes = _get_cluster_member_nodes(graph, member_ids)
    if not member_nodes:
        return None

    # 快照恢复
    existing_scores = state.get("eval_cluster_scores", [])
    if existing_scores:
        logger.info(f"[eval_cluster_scoring] Skipping — {len(existing_scores)} scores already exist")
        return None

    # 构建代表性节点文本
    rep_nodes = state.get("eval_representative_nodes", [])
    representative_text = _build_representative_text(rep_nodes)

    # 维度过滤历史发言
    dim_history = state.get("eval_dimension_speech_history", {})
    conv_guidance = getattr(config, 'conv_guidance', '')
    dimensions = getattr(config, 'eval_dimensions', [])

    return {
        "agents": agents,
        "member_ids": member_ids,
        "member_nodes": member_nodes,
        "cluster_label": cluster_label,
        "cluster_node_id": cluster_node_id,
        "representative_text": representative_text,
        "dim_history": dim_history,
        "conv_guidance": conv_guidance,
        "dimensions": dimensions,
        "baseline_mode": state.get("config", {}).get("baseline_mode", False),
    }


def _resolve_agent_dimensions(agent, dimensions):
    """Resolve which evaluation dimensions an agent is responsible for.

    Returns (agent_dims, agent_dim_keys) — the dimension objects and their keys.
    """
    agent_dim_keys = getattr(agent, 'eval_dimension_keys', []) or []
    if agent_dim_keys:
        agent_dims = [d for d in dimensions if d.key in agent_dim_keys]
        if not agent_dims:
            agent_dims = dimensions
            agent_dim_keys = [d.key for d in dimensions]
    else:
        agent_dims = dimensions
        agent_dim_keys = [d.key for d in dimensions]
    return agent_dims, agent_dim_keys


def _build_scoring_messages(agent, agent_dims, member_nodes, member_ids, cluster_label,
                             representative_text, dim_history, conv_guidance,
                             baseline_mode: bool, cfg=None):
    """Build LLM messages for cluster scoring, handling baseline and normal modes."""
    if baseline_mode:
        cluster_nodes_text = "\n".join(
            f"  - [{n.id}] {n.label}\n"
            f"    详情: {n.description or n.label}"
            for n in member_nodes
        )
        from engine.eval_context import build_dimension_descriptions
        dim_desc = build_dimension_descriptions(agent_dims, for_scoring=True)
        user_content = (
            f"当前处于【标准轮簇级独立评分阶段】。请直接对簇内每个论点进行评分（1-5分），无需分析过程。\n\n"
            f"当前簇主题：{cluster_label}\n\n"
            f"【簇内论点列表】\n{cluster_nodes_text}\n\n"
            f"{representative_text}"
            f"【你负责的评分维度】\n{dim_desc}\n\n"
            f"请直接调用 submit_cluster_scores 工具提交评分。每个节点的每个维度给出整数分数(1-5)和一句简短评价。"
        )
        from engine.eval_context import _build_agent_messages
        return _build_agent_messages(agent, user_content)
    else:
        dim_history_text = _build_dimension_history_text(dim_history, [d.key for d in agent_dims])
        return build_cluster_scoring_context(
            cluster_label=cluster_label,
            cluster_nodes=member_nodes,
            representative_text=representative_text,
            dimension_history_text=dim_history_text,
            agent_state=agent,
            cfg=cfg,
            dimensions=agent_dims,
            conv_guidance=conv_guidance,
        )


async def _broadcast_scoring_result(agent, score_collector, ws_hub):
    """Broadcast scoring result to WebSocket and return agent scores."""
    agent_scores = [s for s in score_collector if s["agent_id"] == agent.id]
    await ws_hub.broadcast({
        "type": "agent_action",
        "data": {
            "agent_id": agent.id,
            "agent_name": agent.name,
            "avatar": agent.avatar_url,
            "action": "eval_cluster_scoring",
            "content": f"评分提交: {len(agent_scores)}条记录",
            "round": 0,
            "timestamp": _now(),
        },
    })
    return agent_scores


async def _run_agent_scoring(agent, member_ids, member_nodes, cluster_label,
                              cluster_node_id, representative_text, dim_history,
                              conv_guidance, dimensions, score_collector,
                              llm_service, ws_hub, cfg,
                              baseline_mode: bool = False) -> Dict[str, Any]:
    """Run a single agent's cluster scoring with tool-based function calling.
    baseline 模式：简化提示词，直接 function call 提交分数（无 thinking）。"""
    try:
        agent_dims, _ = _resolve_agent_dimensions(agent, dimensions)

        messages = _build_scoring_messages(
            agent, agent_dims, member_nodes, member_ids, cluster_label,
            representative_text, dim_history, conv_guidance, baseline_mode, cfg,
        )
        scoring_tools = build_cluster_scoring_tools(agent_dims, member_ids)
        tool_executor = make_cluster_scoring_tool_executor(
            agent_dir=agent.agent_dir or "",
            score_collector=score_collector,
            node_ids=member_ids,
            agent_id=agent.id,
            agent_name=agent.name,
            timestamp_fn=_now,
            dimensions=agent_dims,
        )
        content = await llm_service.chat_with_tools(
            messages, agent.llm_params, scoring_tools, tool_executor,
            caller=f"eval_cluster_scoring:{agent.id}:{cluster_node_id}",
        )

        agent_scores = await _broadcast_scoring_result(agent, score_collector, ws_hub)
        return {"speech": content, "scores": agent_scores}
    except Exception as e:
        logger.error(f"eval_cluster_scoring failed for {agent.id}: {e}")
        return {"speech": f"[评分失败: {e}]", "scores": []}


def make_eval_cluster_scoring_node(llm_service, ws_hub, log_service, cfg):
    """簇批量打分（ReAct + Function Calling，并行）"""

    async def eval_cluster_scoring(state: BrainStormState) -> Dict[str, Any]:
        ctx = _prepare_scoring_context(state, cfg)
        if ctx is None:
            return {}

        score_collector: List[dict] = []

        results = await asyncio.gather(*[
            _run_agent_scoring(
                agent=a,
                member_ids=ctx["member_ids"],
                member_nodes=ctx["member_nodes"],
                cluster_label=ctx["cluster_label"],
                cluster_node_id=ctx["cluster_node_id"],
                representative_text=ctx["representative_text"],
                dim_history=ctx["dim_history"],
                conv_guidance=ctx["conv_guidance"],
                dimensions=ctx["dimensions"],
                score_collector=score_collector,
                llm_service=llm_service,
                ws_hub=ws_hub,
                cfg=cfg,
                baseline_mode=ctx.get("baseline_mode", False),
            )
            for a in ctx["agents"]
        ])

        all_scores = []
        for r in results:
            all_scores.extend(r["scores"])

        return {
            "eval_cluster_scores": all_scores,
        }

    return eval_cluster_scoring
