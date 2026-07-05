"""
评估阶段辅助函数 — 图谱遍历、簇队列构建、共享上下文工具。
"""
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List

from engine.state import BrainStormState
from models.graph_models import KnowledgeGraph

logger = logging.getLogger(__name__)


def _calc_node_depths(cluster_nodes, node_map: Dict[str, Any]) -> None:
    """Calculate depth for each cluster node using memoized recursion, storing in _depth."""
    depth_memo: Dict[str, int] = {}

    def calc_depth(nid: str) -> int:
        if nid in depth_memo:
            return depth_memo[nid]
        n = node_map.get(nid)
        if not n or not n.parent_ids:
            depth_memo[nid] = 0
            return 0
        d = max(calc_depth(pid) for pid in n.parent_ids) + 1
        depth_memo[nid] = d
        return d

    for cn in cluster_nodes:
        cn._depth = calc_depth(cn.id)


def _collect_descendants(node_id: str, node_map: dict, visited: set) -> list:
    """Recursively collect all descendant node IDs, skipping other cluster nodes."""
    result = []
    n = node_map.get(node_id)
    if not n:
        return result
    for cid in getattr(n, 'children_ids', []):
        if cid in visited or cid not in node_map:
            continue
        visited.add(cid)
        child = node_map[cid]
        # 跳过其它簇节点（type=subtopic, created_by=host）
        if child.type == "subtopic" and child.created_by == "host":
            continue
        result.append(cid)
        result.extend(_collect_descendants(cid, node_map, visited))
    return result


def _build_cluster_queue(graph, strategy: str):
    """Build cluster evaluation queue: find clusters, compute depth, sort, collect members.

    Returns (cluster_queue, all_clustered_member_ids).
    """
    from .utils import _parse_config

    node_map = {n.id: n for n in graph.nodes}
    cluster_nodes = [
        n for n in graph.nodes
        if n.type == "subtopic" and n.created_by == "host"
    ]
    _calc_node_depths(cluster_nodes, node_map)

    # 按策略排序
    if strategy == "bottom_up":
        cluster_nodes.sort(key=lambda cn: (-getattr(cn, '_depth', 0), cn.label))
    else:
        cluster_nodes.sort(key=lambda cn: (getattr(cn, '_depth', 0), cn.label))

    cluster_queue = []
    all_clustered_member_ids = set()

    for cn in cluster_nodes:
        member_ids = _collect_descendants(cn.id, node_map, set())
        if not member_ids:
            continue
        all_clustered_member_ids.update(member_ids)
        cluster_queue.append({
            "cluster_node_id": cn.id,
            "abstract_label": cn.label,
            "member_node_ids": member_ids,
        })

    return cluster_queue, all_clustered_member_ids


async def _handle_orphan_nodes(graph, cluster_queue: list,
                                all_clustered_member_ids: set,
                                kg_service, persist_service) -> int:
    """Find orphan nodes, create a synthetic '其它' cluster, update graph.

    Returns the number of orphan nodes found (0 if none).
    """
    from models.graph_models import GraphNode, GraphEdge

    # ── 收集未被归纳到任何簇的孤儿节点，创建"其它"簇 ──
    orphan_nodes = [
        n for n in graph.nodes
        if n.type != "topic"
        and n.id not in all_clustered_member_ids
        and not (n.type == "subtopic" and n.created_by == "host")
        and not getattr(n, "eval_status", None)  # 未评估过的
    ]
    if not orphan_nodes:
        return 0

    orphan_member_ids = [n.id for n in orphan_nodes]
    orphan_cluster_id = f"node_orphan_{uuid.uuid4().hex[:8]}"
    logger.info(
        f"[eval_init] Found {len(orphan_nodes)} orphan nodes not in any cluster, "
        f"creating synthetic '其它' cluster: {orphan_member_ids}"
    )
    # 在图谱中创建真实的簇节点，使下游流程无需特殊处理
    orphan_cluster_node = GraphNode(
        id=orphan_cluster_id, type="subtopic", label="其它",
        description=f"归纳自{len(orphan_nodes)}个未被分类的发散轮观点",
        created_at=datetime.now().isoformat(), content_type="summary",
        parent_ids=["topic_root"], children_ids=orphan_member_ids,
        created_by="host", status="active",
    )
    graph.nodes.append(orphan_cluster_node)
    graph.edges.append(GraphEdge(
        source="topic_root", target=orphan_cluster_id, relation="has_subtopic"
    ))
    # 更新 topic_root 的 children_ids：移除孤儿节点ID，加入孤儿簇ID
    orphan_id_set = set(orphan_member_ids)
    topic_root = next((n for n in graph.nodes if n.type == "topic"), None)
    if topic_root:
        topic_root.children_ids = [
            cid for cid in topic_root.children_ids if cid not in orphan_id_set
        ]
        topic_root.children_ids.append(orphan_cluster_id)
    # 删除 topic_root → 孤儿节点 的旧边
    graph.edges = [
        e for e in graph.edges
        if not (e.source == "topic_root" and e.target in orphan_id_set)
    ]
    # 将孤儿节点的 parent_ids 指向新簇
    for n in graph.nodes:
        if n.id in orphan_id_set:
            n.parent_ids = [orphan_cluster_id]
    # 添加 孤儿簇 → 孤儿节点 的新边
    for oid in orphan_member_ids:
        graph.edges.append(GraphEdge(
            source=orphan_cluster_id, target=oid, relation="has_subtopic"
        ))
    # 加入簇队列
    cluster_queue.append({
        "cluster_node_id": orphan_cluster_id,
        "abstract_label": "其它",
        "member_node_ids": orphan_member_ids,
    })
    # 持久化图谱变更
    kg_service.set_graph(graph)
    await persist_service.save_graph(graph)
    return len(orphan_nodes)


# ════════════════════════════════════════════════════════════════════════════
# 共享上下文辅助函数
# ════════════════════════════════════════════════════════════════════════════

def _get_current_cluster(state: BrainStormState):
    """辅助函数：获取当前簇信息"""
    queue = state.get("eval_cluster_queue", [])
    idx = state.get("eval_current_cluster_index", 0)
    if idx >= len(queue):
        return None, None, None
    cluster = queue[idx]
    return cluster, idx, len(queue)


def _get_cluster_member_nodes(graph, member_ids):
    """辅助函数：获取簇内成员节点对象"""
    node_map = {n.id: n for n in graph.nodes}
    return [node_map[mid] for mid in member_ids if mid in node_map]


def _build_cluster_relations_text(cluster_node, member_nodes):
    """辅助函数：构建簇内父子关系文本（支持嵌套后代节点，过滤 host 创建的簇主题）"""
    if not cluster_node:
        return ""
    # 过滤掉 host 创建的簇主题节点（type=subtopic, created_by=host）
    filtered_members = [
        mn for mn in member_nodes
        if not (mn.type == "subtopic" and mn.created_by == "host")
    ]
    if not filtered_members:
        return ""
    node_map = {mn.id: mn for mn in filtered_members}
    lines = []
    for mn in filtered_members:
        # 显示实际父节点标签（可能是簇节点，也可能是簇内其它成员节点）
        parent_info = ""
        for pid in mn.parent_ids:
            if pid == cluster_node.id:
                parent_info = f" ← 直接子节点"
            elif pid in node_map:
                parent_info = f" ← 子节点 of [{node_map[pid].label}]"
        lines.append(f"  └─ [{mn.id}] {mn.label}{parent_info}\n      详情: {mn.description or mn.label}")
    return "\n".join(lines)


def _build_representative_text(representative_nodes):
    """辅助函数：构建代表性节点文本"""
    if not representative_nodes:
        return ""
    lines = ["【上一簇代表性节点（打分参考锚点）】"]
    for rn in representative_nodes:
        score_info = rn.get("scores_summary", {})
        score_str = ", ".join(f"{k}={v}" for k, v in score_info.items()) if score_info else ""
        lines.append(f"  - {rn.get('label', '')} [{score_str}]")
    lines.append("")
    return "\n".join(lines)


def _build_dimension_history_text(dim_history, agent_dim_keys):
    """辅助函数：构建维度过滤的发言历史文本"""
    if not dim_history or not agent_dim_keys:
        return ""
    lines = ["【同维度历史发言（仅展示与你负责维度相同的历史）】"]
    has_any = False
    for dim_key in agent_dim_keys:
        speeches = dim_history.get(dim_key, [])
        if speeches:
            has_any = True
            lines.append(f"  维度[{dim_key}]:")
            for s in speeches[-3:]:  # 最近3条
                lines.append(f"    - {s.get('agent_name', '?')}: {s.get('content', '')[:100]}")
    if not has_any:
        lines.append("  （无同维度历史发言）")
    lines.append("")
    return "\n".join(lines)


# ════════════════════════════════════════════════════════════════════════════
# 阈值判定辅助函数
# ════════════════════════════════════════════════════════════════════════════

async def _evaluate_node_threshold(node, nid, scores, dimensions, config, ws_hub):
    """Evaluate a single node against threshold: compute dim averages, mark is_discarded."""
    node_scores = [s for s in scores if s.get("node_id") == nid]
    if not node_scores:
        node.is_discarded = False
        return

    dim_avgs = {}
    dim_min_max = {}
    for d in dimensions:
        dim_scores = [s["score"] for s in node_scores if s.get("dimension") == d.key and "score" in s]
        dim_avgs[d.key] = sum(dim_scores) / len(dim_scores) if dim_scores else 0
        if dim_scores:
            dim_min_max[d.key] = {"min": min(dim_scores), "max": max(dim_scores)}

    overall = sum(dim_avgs.values()) / len(dimensions) if dimensions else 0

    # 严格AND判定
    passed = all(
        dim_avgs.get(d.key, 0) >= d.threshold for d in dimensions
    ) and overall >= config.eval_t_overall

    if not passed:
        node.is_discarded = True

    # 存储评分数据
    node.eval_scores = {
        "dimension_averages": {k: round(v, 2) for k, v in dim_avgs.items()},
        "dimension_min_max": dim_min_max,
        "overall": round(overall, 2),
        "per_agent": {},
    }
    agent_scores = {}
    for s in node_scores:
        aid = s.get("agent_id", "unknown")
        if aid not in agent_scores:
            agent_scores[aid] = {}
        agent_scores[aid][s.get("dimension", "unknown")] = {
            "score": s.get("score", 0),
            "comment": s.get("comment", ""),
        }
    node.eval_scores["per_agent"] = agent_scores
    node.eval_status = "completed"
    node.eval_completed_at = datetime.now().isoformat()

    await ws_hub.broadcast_node_evaluated(
        node_id=nid,
        eval_scores=node.eval_scores,
        is_discarded=node.is_discarded,
        eval_status=node.eval_status or "completed",
        eval_completed_at=node.eval_completed_at,
    )


# ════════════════════════════════════════════════════════════════════════════
# 代表性节点选择辅助函数
# ════════════════════════════════════════════════════════════════════════════

def _build_node_scores_text(member_nodes, scores):
    """Build formatted score text for representative selection."""
    scores_by_node = {}
    for s in scores:
        nid = s.get("node_id", "")
        if nid not in scores_by_node:
            scores_by_node[nid] = []
        scores_by_node[nid].append(f"{s.get('dimension', '?')}={s.get('score', 0)}")
    lines = []
    for mn in member_nodes:
        score_str = ", ".join(scores_by_node.get(mn.id, []))
        lines.append(f"  - [{mn.id}] {mn.label} | 评分: {score_str or 'N/A'}")
    return "\n".join(lines)


async def _process_representative_selection(parsed, graph, scores, cluster_label, ws_hub):
    """Process LLM response for representative node selection."""
    rep_ids = parsed.get("representative_node_ids", [])
    reason = parsed.get("reason", "")
    node_map = {n.id: n for n in graph.nodes}
    new_reps = []
    for rid in rep_ids[:2]:
        node = node_map.get(rid)
        if node:
            node.is_representative = True
            node_scores = [s for s in scores if s.get("node_id") == rid]
            scores_summary = {}
            for s in node_scores:
                scores_summary[s.get("dimension", "")] = s.get("score", 0)
            new_reps.append({
                "node_id": rid, "label": node.label,
                "scores_summary": scores_summary,
            })
    await ws_hub.broadcast({
        "type": "system_message",
        "data": {
            "action": "eval_representative",
            "cluster_label": cluster_label,
            "representative_ids": rep_ids[:2],
            "reason": reason[:100],
        },
    })
    return new_reps


# ════════════════════════════════════════════════════════════════════════════
# 复用性总结辅助函数
# ════════════════════════════════════════════════════════════════════════════

def _build_discussion_speeches(cluster_speeches) -> str:
    """Assemble discussion speeches from cluster speeches for abstract context."""
    from config import parse_thinking_answer
    if not cluster_speeches:
        return "（无讨论记录）"
    speech_parts = []
    for s in cluster_speeches:
        _, answer = parse_thinking_answer(s.get("content", ""))
        speech_parts.append(f'<speech agent="{s.get("agent_name", "?")}">{answer}</speech>')
    return "\n".join(speech_parts)


async def _run_abstract_agent(agent, cluster_label, member_nodes, discussion_speeches,
                               conv_guidance, llm_service, ws_hub, cfg) -> Dict[str, Any]:
    """Run a single agent's cluster abstraction: call LLM, broadcast, return result."""
    from .utils import _now, _safe_parse_json
    from engine.eval_context import build_cluster_abstract_context
    try:
        messages = build_cluster_abstract_context(
            cluster_label=cluster_label,
            cluster_nodes=member_nodes,
            discussion_speeches=discussion_speeches,
            agent_state=agent,
            cfg=cfg,
            conv_guidance=conv_guidance,
        )
        content = await llm_service.chat(
            messages, agent.llm_params,
            caller=f"eval_cluster_abstract:{agent.id}",
        )
        parsed = _safe_parse_json(content)
        abstractions = []
        if parsed and "abstractions" in parsed:
            abstractions = parsed["abstractions"]
        else:
            for mn in member_nodes:
                abstractions.append({"node_id": mn.id, "abstraction": content[:100]})

        await ws_hub.broadcast({
            "type": "agent_action",
            "data": {
                "agent_id": agent.id, "agent_name": agent.name,
                "avatar": agent.avatar_url,
                "action": "eval_cluster_abstract",
                "content": f"复用性总结: {len(abstractions)}个节点",
                "round": 0, "timestamp": _now(),
            },
        })
        return {
            "agent_id": agent.id, "agent_name": agent.name,
            "abstractions": abstractions, "timestamp": _now(),
        }
    except Exception as e:
        logger.error(f"eval_cluster_abstract failed for {agent.id}: {e}")
        return {
            "agent_id": agent.id, "agent_name": agent.name,
            "abstractions": [], "timestamp": _now(),
        }


# ════════════════════════════════════════════════════════════════════════════
# 合并辅助函数
# ════════════════════════════════════════════════════════════════════════════

async def _process_merge_conclusions(conclusions, graph, cluster_node_id,
                                       ws_hub, persist_service) -> Dict[str, Any]:
    """Process merge conclusions: update nodes, broadcast events, persist graph."""
    from .utils import _now
    node_map = {n.id: n for n in graph.nodes}

    for conc in conclusions:
        conc_member_ids = conc.get("member_node_ids", [])
        conc_text = conc.get("conclusion", "")
        keep_score_node_id = conc.get("keep_score_node_id", "")

        for mid in conc_member_ids:
            mn = node_map.get(mid)
            if mn:
                mn.cluster_conclusion = conc_text

        keep_node_id = (
            keep_score_node_id
            if keep_score_node_id in conc_member_ids
            else conc_member_ids[0] if conc_member_ids else None
        )
        if not keep_node_id:
            continue

        keep_node = node_map.get(keep_node_id)
        if not keep_node:
            continue

        keep_node.original_content = keep_node.label
        keep_node.label = conc_text[:60]
        keep_node.description = conc_text

        await ws_hub.broadcast_node_merged(
            node_id=keep_node_id,
            label=keep_node.label,
            original_content=keep_node.original_content,
            reason=f"合并自{len(conc_member_ids)}个节点" if len(conc_member_ids) > 1 else "复用性重写",
            agent_abstractions=[],
        )

        for mid in conc_member_ids:
            if mid != keep_node_id:
                mn = node_map.get(mid)
                if mn:
                    mn.status = "merged"
                    mn.is_discarded = True
                    mn.duplicate_of = keep_node_id

    await persist_service.save_graph(graph)

    await ws_hub.broadcast({
        "type": "system_message",
        "data": {
            "action": "eval_cluster_merge",
            "cluster_node_id": cluster_node_id,
            "conclusions_count": len(conclusions),
        },
    })

    return {"knowledge_graph": graph.model_dump()}
