"""
评估阶段（evaluation phase）节点实现 — 按簇批量评估、打分、合并。
"""
import asyncio
import logging
from typing import Any, Dict, List

from engine.eval_context import (
    build_cluster_representative_context,
    build_cluster_merge_context,
)
from engine.state import BrainStormState
from models.agent import AgentState, LLMParams

from .utils import (
    _now, _parse_agents_conv, _parse_config, _parse_graph,
    _safe_parse_json, _debug_step_gate,
)
from .eval_helpers import (
    _build_cluster_queue,
    _handle_orphan_nodes,
    _get_current_cluster,
    _get_cluster_member_nodes,
    _build_representative_text,
    _evaluate_node_threshold,
    _build_node_scores_text,
    _process_representative_selection,
    _build_discussion_speeches,
    _run_abstract_agent,
    _process_merge_conclusions,
)
from .eval_discuss import (
    make_eval_cluster_discuss_node,
    make_eval_cluster_scoring_node,
)

logger = logging.getLogger(__name__)


def make_eval_init_node(kg_service, ws_hub, persist_service):
    """评估初始化：从知识图谱构建按簇评估队列，按策略排序"""

    async def eval_init(state: BrainStormState) -> Dict[str, Any]:
        config = _parse_config(state)
        graph = _parse_graph(state)
        strategy = config.eval_traversal_order  # "top_down" | "bottom_up"

        # 如果队列已有值，说明已初始化过（快照恢复场景），保留进度
        existing_queue = state.get("eval_cluster_queue", [])
        existing_index = state.get("eval_current_cluster_index", 0)
        if existing_queue:
            logger.info(
                f"[eval_init] Cluster queue already initialized ({len(existing_queue)} clusters, "
                f"index={existing_index}), skipping rebuild"
            )
            return {
                "eval_cluster_queue": existing_queue,
                "eval_current_cluster_index": existing_index,
            }

        cluster_queue, all_clustered_member_ids = _build_cluster_queue(graph, strategy)
        if not cluster_queue:
            return {"eval_cluster_queue": [], "eval_current_cluster_index": 0}

        orphan_count = await _handle_orphan_nodes(
            graph, cluster_queue, all_clustered_member_ids, kg_service, persist_service
        )

        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "eval_init",
                "strategy": strategy,
                "cluster_count": len(cluster_queue),
                "orphan_count": orphan_count,
            },
        })

        result: Dict[str, Any] = {
            "eval_cluster_queue": cluster_queue,
            "eval_current_cluster_index": 0,
        }
        # 如果创建了孤儿簇节点，同步更新 state 中的图谱
        if orphan_count:
            result["knowledge_graph"] = graph.model_dump()
        return result

    return eval_init


def make_eval_cluster_start_node(ws_hub):
    """簇评估开始：重置当前簇的状态字段，广播簇信息"""

    async def eval_cluster_start(state: BrainStormState) -> Dict[str, Any]:
        queue = state.get("eval_cluster_queue", [])
        idx = state.get("eval_current_cluster_index", 0)
        if idx >= len(queue):
            return {}

        cluster = queue[idx]
        cluster_label = cluster.get("abstract_label", "")
        member_ids = cluster.get("member_node_ids", [])

        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "eval_cluster_start",
                "cluster_node_id": cluster.get("cluster_node_id", ""),
                "cluster_label": cluster_label,
                "member_count": len(member_ids),
                "cluster_index": idx + 1,
                "total_clusters": len(queue),
            },
        })

        return {
            "eval_cluster_speeches": [],
            "eval_cluster_scores": [],
            "eval_cluster_abstractions": [],
        }

    return eval_cluster_start


def make_eval_next_cluster_node(ws_hub, get_step_event=None):
    """下一簇：递增簇索引，将当前簇维度发言追加到历史，决定继续或结束"""

    async def eval_next_cluster(state: BrainStormState) -> Dict[str, Any]:
        queue = state.get("eval_cluster_queue", [])
        idx = state.get("eval_current_cluster_index", 0)

        # 将当前簇的讨论发言按维度追加到历史
        dim_history = dict(state.get("eval_dimension_speech_history", {}))
        cluster_speeches = state.get("eval_cluster_speeches", [])
        for speech in cluster_speeches:
            dims = speech.get("dimensions", [])
            for dim_key in dims:
                if dim_key not in dim_history:
                    dim_history[dim_key] = []
                dim_history[dim_key].append({
                    "agent_id": speech.get("agent_id", ""),
                    "agent_name": speech.get("agent_name", ""),
                    "content": speech.get("answer", speech.get("content", "")),
                    "cluster_label": queue[idx].get("abstract_label", "") if idx < len(queue) else "",
                    "timestamp": speech.get("timestamp", ""),
                })

        next_idx = idx + 1
        updates: Dict[str, Any] = {
            "eval_current_cluster_index": next_idx,
            "eval_dimension_speech_history": dim_history,
        }

        if next_idx >= len(queue):
            updates["phase"] = "done"
            await ws_hub.broadcast({
                "type": "system_message",
                "data": {
                    "action": "eval_complete",
                    "total_clusters": len(queue),
                },
            })
            if get_step_event is not None:
                await _debug_step_gate(
                    state, ws_hub, get_step_event,
                    label="eval_all_clusters_complete",
                )
        else:
            await ws_hub.broadcast({
                "type": "system_message",
                "data": {
                    "action": "eval_progress",
                    "current": next_idx + 1,
                    "total": len(queue),
                },
            })
            if get_step_event is not None:
                await _debug_step_gate(
                    state, ws_hub, get_step_event,
                    label=f"eval_cluster_{idx + 1}/{len(queue)}",
                )

        return updates

    return eval_next_cluster


# ════════════════════════════════════════════════════════════════════════════
# 簇阈值判定
# ════════════════════════════════════════════════════════════════════════════

def make_eval_cluster_threshold_node(kg_service, ws_hub, persist_service, cfg):
    """簇阈值判定：对簇内每个节点分别计算维度平均分，按阈值规则标记 is_discarded"""

    async def eval_cluster_threshold(state: BrainStormState) -> Dict[str, Any]:
        config = _parse_config(state)
        graph = _parse_graph(state)

        cluster, idx, total = _get_current_cluster(state)
        if not cluster:
            return {}

        member_ids = cluster.get("member_node_ids", [])
        cluster_node_id = cluster.get("cluster_node_id", "")
        scores = state.get("eval_cluster_scores", [])
        dimensions = config.eval_dimensions
        node_map = {n.id: n for n in graph.nodes}

        for nid in member_ids:
            node = node_map.get(nid)
            if not node:
                continue
            try:
                await _evaluate_node_threshold(node, nid, scores, dimensions, config, ws_hub)
            except Exception as e:
                logger.error(f"eval_cluster_threshold failed for {nid}: {e}", exc_info=True)

        await persist_service.save_graph(graph)
        await ws_hub.broadcast({
            "type": "system_message",
            "data": {
                "action": "eval_cluster_threshold",
                "cluster_node_id": cluster_node_id,
                "member_count": len(member_ids),
            },
        })
        return {"knowledge_graph": graph.model_dump()}

    return eval_cluster_threshold


# ════════════════════════════════════════════════════════════════════════════
# 选择代表性节点
# ════════════════════════════════════════════════════════════════════════════

def make_eval_select_representative_node(llm_service, ws_hub, cfg):
    """主持人从当前簇中选1~2个代表性节点，供下一簇打分参考"""

    async def eval_select_representative(state: BrainStormState) -> Dict[str, Any]:
        graph = _parse_graph(state)

        cluster, idx, total = _get_current_cluster(state)
        if not cluster:
            return {}

        member_ids = cluster.get("member_node_ids", [])
        cluster_label = cluster.get("abstract_label", "")
        member_nodes = _get_cluster_member_nodes(graph, member_ids)
        scores = state.get("eval_cluster_scores", [])

        cluster_nodes_scores_text = _build_node_scores_text(member_nodes, scores)
        host_params = LLMParams(temperature=0.2, top_p=0.9)
        messages = build_cluster_representative_context(
            cluster_label=cluster_label,
            cluster_nodes_scores_text=cluster_nodes_scores_text,
            cfg=cfg,
        )

        representative_nodes = list(state.get("eval_representative_nodes", []))
        try:
            content = await llm_service.chat(
                messages, host_params, caller="eval_select_representative",
            )
            parsed = _safe_parse_json(content)
            if parsed:
                representative_nodes = await _process_representative_selection(
                    parsed, graph, scores, cluster_label, ws_hub,
                )
        except Exception as e:
            logger.error(f"eval_select_representative failed: {e}", exc_info=True)

        return {
            "eval_representative_nodes": representative_nodes,
            "knowledge_graph": graph.model_dump(),
        }

    return eval_select_representative


# ════════════════════════════════════════════════════════════════════════════
# 复用性总结
# ════════════════════════════════════════════════════════════════════════════

def make_eval_cluster_abstract_node(llm_service, ws_hub, log_service, cfg):
    """Agent对簇内节点做复用性总结"""

    async def eval_cluster_abstract(state: BrainStormState) -> Dict[str, Any]:
        agents = _parse_agents_conv(state)
        graph = _parse_graph(state)
        config = _parse_config(state)

        cluster, idx, total = _get_current_cluster(state)
        if not cluster:
            return {}

        member_ids = cluster.get("member_node_ids", [])
        cluster_label = cluster.get("abstract_label", "")
        member_nodes = _get_cluster_member_nodes(graph, member_ids)

        # 快照恢复
        existing = state.get("eval_cluster_abstractions", [])
        if existing:
            logger.info(f"[eval_cluster_abstract] Skipping — {len(existing)} abstractions already exist")
            return {"eval_cluster_abstractions": existing}

        discussion_speeches = _build_discussion_speeches(
            state.get("eval_cluster_speeches", [])
        )
        conv_guidance = getattr(config, 'conv_guidance', '')

        results = await asyncio.gather(*[
            _run_abstract_agent(
                a, cluster_label, member_nodes, discussion_speeches,
                conv_guidance, llm_service, ws_hub, cfg,
            )
            for a in agents
        ])
        return {"eval_cluster_abstractions": list(results)}

    return eval_cluster_abstract


# ════════════════════════════════════════════════════════════════════════════
# 合并
# ════════════════════════════════════════════════════════════════════════════

def _build_merge_context(state, cfg):
    """Build merge context: parse state, get cluster info, construct LLM messages.

    Returns a context dict with messages, graph, and cluster_node_id, or None if no cluster.
    """
    graph = _parse_graph(state)
    agents = _parse_agents_conv(state)

    cluster, idx, total = _get_current_cluster(state)
    if not cluster:
        return None

    member_ids = cluster.get("member_node_ids", [])
    cluster_label = cluster.get("abstract_label", "")
    cluster_node_id = cluster.get("cluster_node_id", "")
    member_nodes = _get_cluster_member_nodes(graph, member_ids)

    abstractions = state.get("eval_cluster_abstractions", [])
    scores = state.get("eval_cluster_scores", [])

    host_params = LLMParams(temperature=0.3, top_p=0.9)
    messages = build_cluster_merge_context(
        cluster_label=cluster_label,
        cluster_nodes=member_nodes,
        agent_abstractions=abstractions,
        cluster_scores=scores,
        cfg=cfg,
        agent_count=len(agents),
    )

    return {
        "messages": messages,
        "host_params": host_params,
        "graph": graph,
        "cluster_node_id": cluster_node_id,
    }


def make_eval_cluster_merge_node(llm_service, kg_service, ws_hub, persist_service, cfg):
    """主持人复用性合并：查看各Agent复用性总结，合并相似节点，重写原节点内容而非创建新节点"""

    async def eval_cluster_merge(state: BrainStormState) -> Dict[str, Any]:
        ctx = _build_merge_context(state, cfg)
        if ctx is None:
            return {}

        try:
            content = await llm_service.chat(
                ctx["messages"], ctx["host_params"], caller="eval_cluster_merge",
            )
            parsed = _safe_parse_json(content)
            if parsed and "conclusions" in parsed:
                return await _process_merge_conclusions(
                    parsed["conclusions"], ctx["graph"], ctx["cluster_node_id"],
                    ws_hub, persist_service,
                )
        except Exception as e:
            logger.error(f"eval_cluster_merge failed: {e}", exc_info=True)

        return {"knowledge_graph": ctx["graph"].model_dump()}

    return eval_cluster_merge
