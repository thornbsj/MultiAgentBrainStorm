"""
发散轮→收敛阶段过渡节点实现（图谱归纳与论点排序）。
"""
import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List

from engine.state import BrainStormState
from models.agent import LLMParams
from models.graph_models import KnowledgeGraph

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers extracted from _diverge_graph_abstract_executor
# ---------------------------------------------------------------------------

def _collect_all_descendants(node_id, node_map):
    """递归收集某节点的所有后代节点 ID"""
    result = []
    visited = set()
    stack = [node_id]
    while stack:
        nid = stack.pop()
        if nid in visited:
            continue
        visited.add(nid)
        node = node_map.get(nid)
        if node:
            for child_id in node.children_ids:
                if child_id not in visited:
                    result.append(child_id)
                    stack.append(child_id)
    return result


async def _backup_diverge_graph(graph, session_id, persist_service):
    """备份发散轮图谱到本地文件，返回备份文件名。"""
    import os
    from config import AppConfig
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"diverge_graph_{session_id}_{timestamp}.json"
    backup_path = os.path.join(AppConfig.GRAPH_BACKUPS_DIR, backup_filename)
    try:
        os.makedirs(AppConfig.GRAPH_BACKUPS_DIR, exist_ok=True)
        await persist_service._write_json(backup_path, graph.model_dump())
        logger.info(f"Diverge graph backed up to: {backup_path}")
    except Exception as e:
        logger.error(f"Failed to backup diverge graph: {e}")
    return backup_filename


MERGE_CLUSTER_TOOL = {
    "type": "function",
    "function": {
        "name": "merge_cluster",
        "description": "将一组语义相近的顶级节点归纳为一个更抽象的主题节点",
        "parameters": {
            "type": "object",
            "properties": {
                "abstract_label": {
                    "type": "string",
                    "description": "归纳后的抽象主题标签，不超过20字"
                },
                "member_node_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "属于该组的顶级节点ID列表"
                }
            },
            "required": ["abstract_label", "member_node_ids"]
        }
    }
}


def _make_merge_cluster_executor(clusters, valid_top_level_ids):
    """Create a merge_cluster tool executor that collects clusters."""

    async def merge_cluster_executor(tool_name: str, args: dict) -> str:
        abstract_label = args.get("abstract_label", "")
        member_ids = args.get("member_node_ids", [])
        if not abstract_label or not member_ids:
            return json.dumps(
                {"status": "error", "message": "缺少必要参数: abstract_label 或 member_node_ids"},
                ensure_ascii=False,
            )
        invalid_ids = [mid for mid in member_ids if mid not in valid_top_level_ids]
        if invalid_ids:
            available_list = ", ".join(sorted(valid_top_level_ids))
            return json.dumps(
                {"status": "error", "message": f"以下节点ID不存在: {invalid_ids}。请仅使用以下有效顶级节点ID: [{available_list}]"},
                ensure_ascii=False,
            )
        clusters.append({"abstract_label": abstract_label, "member_node_ids": member_ids})
        return json.dumps({"status": "ok", "message": f"已归纳: {abstract_label}"}, ensure_ascii=False)

    return merge_cluster_executor


async def _cluster_top_level_nodes_llm(llm_service, top_level_nodes, state, cfg):
    """通过 LLM 对顶级节点进行语义聚类，返回聚类结果列表。
    每个聚类为 {"abstract_label": str, "member_node_ids": [str]}。
    若 LLM 无结果则回退为每个顶级节点独立成簇。"""
    clusters = []
    valid_top_level_ids = {n.id for n in top_level_nodes}

    # 仅展示顶级节点给 LLM（不包含子节点）
    nodes_list = "\n".join(
        f"  - [{n.id}] {n.label}\n    详情: {n.description or n.label}"
        for n in top_level_nodes
    )
    topic = state.get("topic", "")
    topic_description = state.get("topic_description", "")
    messages = [
        {"role": "user", "content": cfg.HOST_GRAPH_ABSTRACT_INSTRUCTION.format(
            topic=topic,
            topic_description=topic_description,
            existing_nodes=nodes_list
        )},
    ]
    host_params = LLMParams(temperature=0.3, top_p=0.9)
    tool_executor = _make_merge_cluster_executor(clusters, valid_top_level_ids)

    try:
        from services.tool_runner import ToolCallRunner
        runner = ToolCallRunner(llm_service=llm_service, max_loops=10, max_tool_retries=3)
        content = await runner.run(
            messages=messages, params=host_params, tools=[MERGE_CLUSTER_TOOL],
            tool_executor=tool_executor, caller="diverge_graph_abstract",
        )
    except Exception as e:
        logger.error(f"diverge_graph_abstract LLM call failed: {e}")

    # LLM 降级：若无聚类结果，回退为每个顶级节点独立成簇
    if not clusters:
        logger.warning("Graph abstraction: LLM produced no clusters, using top-level nodes directly")
        for tl_node in top_level_nodes:
            clusters.append({
                "abstract_label": tl_node.label,
                "member_node_ids": [tl_node.id],
            })

    return clusters


def _expand_clusters_with_descendants(clusters, descendants_map, top_level_id_set):
    """将每个簇的 member_node_ids 扩展为包含顶级成员的所有后代。就地修改 clusters。"""
    for cluster in clusters:
        top_level_member_ids = list(cluster["member_node_ids"])
        all_member_ids = list(top_level_member_ids)
        for tl_mid in top_level_member_ids:
            for desc_id in descendants_map.get(tl_mid, []):
                if desc_id not in all_member_ids:
                    all_member_ids.append(desc_id)
        cluster["member_node_ids"] = all_member_ids


def _find_orphan_ids(graph_nodes, top_level_id_set, descendants_map):
    """查找不在任何顶级节点子树中的非 topic 节点 ID。"""
    all_descendant_ids = set()
    for desc_list in descendants_map.values():
        all_descendant_ids.update(desc_list)
    return [
        n.id for n in graph_nodes
        if n.type != "topic"
        and n.id not in top_level_id_set
        and n.id not in all_descendant_ids
    ]


def _add_cluster_node(cluster, top_level_id_set, new_nodes, new_edges, topic_root_idx, node_map_new):
    """Create a single cluster node, update parent_ids, and add edges."""
    from models.graph_models import GraphEdge, GraphNode

    cluster_label = cluster["abstract_label"]
    member_ids = cluster["member_node_ids"]
    tl_member_ids = [mid for mid in member_ids if mid in top_level_id_set]
    cluster_node_id = f"node_{uuid.uuid4().hex[:8]}"

    cluster_node = GraphNode(
        id=cluster_node_id, type="subtopic", label=cluster_label,
        description=f"归纳自{len(tl_member_ids)}个顶级节点（含{len(member_ids)}个后代）",
        created_at=datetime.now().isoformat(), content_type="summary",
        parent_ids=["topic_root"], children_ids=[],
        created_by="host", status="active",
    )
    new_nodes.append(cluster_node)
    new_edges.append(GraphEdge(
        source="topic_root", target=cluster_node_id, relation="has_subtopic"
    ))
    if topic_root_idx is not None:
        new_nodes[topic_root_idx].children_ids.append(cluster_node_id)

    # 仅更新顶级成员的 parent_ids：将 "topic_root" 替换为 cluster_node_id
    for n in new_nodes:
        if n.id in tl_member_ids and "topic_root" in n.parent_ids:
            n.parent_ids = [
                cluster_node_id if pid == "topic_root" else pid
                for pid in n.parent_ids
            ]

    # 添加 簇节点 → 成员 的边
    member_id_set = set(member_ids)
    direct_child_ids: List[str] = []
    for mid in member_ids:
        if mid in top_level_id_set:
            direct_child_ids.append(mid)
            continue
        mid_node = node_map_new.get(mid)
        if not mid_node or not (set(mid_node.parent_ids) & member_id_set):
            direct_child_ids.append(mid)

    for mid in direct_child_ids:
        cluster_node.children_ids.append(mid)
        new_edges.append(GraphEdge(
            source=cluster_node_id, target=mid, relation="has_subtopic"
        ))


def _rewrite_graph_with_clusters(graph, clusters, top_level_id_set):
    """根据聚类结果重构图谱：创建簇节点，重连边和父子关系。返回新的 KnowledgeGraph。"""
    from models.graph_models import GraphEdge, GraphNode

    new_nodes: List[GraphNode] = [n.model_copy() for n in graph.nodes]
    new_edges: List[GraphEdge] = [e.model_copy() for e in graph.edges]

    topic_root_idx = next(
        (i for i, n in enumerate(new_nodes) if n.type == "topic"), None
    )
    node_map_new = {n.id: n for n in new_nodes}

    # 收集所有被纳入簇的节点 ID
    all_clustered_ids = set()
    for cluster in clusters:
        all_clustered_ids.update(cluster["member_node_ids"])

    # 移除 topic_root → 被聚类节点 的旧边和 children_ids 引用
    if topic_root_idx is not None:
        new_nodes[topic_root_idx].children_ids = [
            cid for cid in new_nodes[topic_root_idx].children_ids
            if cid not in all_clustered_ids
        ]
    new_edges = [
        e for e in new_edges
        if not (e.source == "topic_root" and e.target in all_clustered_ids)
    ]

    # 为每个簇创建簇节点
    for cluster in clusters:
        _add_cluster_node(cluster, top_level_id_set, new_nodes, new_edges, topic_root_idx, node_map_new)

    return KnowledgeGraph(nodes=new_nodes, edges=new_edges)


def _build_sorted_topics(nodes):
    """从图谱节点中构建 sorted_topics 列表。"""
    sorted_topics = []
    for n in nodes:
        if n.type == "topic":
            continue
        sorted_topics.append({
            "id": n.id, "label": n.label, "source_agents": [n.created_by],
            "div_round": 0,
            "created_at": n.created_at if isinstance(n.created_at, str) else n.created_at.isoformat() if n.created_at else "",
        })
    return sorted_topics


async def _prepare_graph_clusters(graph, top_level_nodes, llm_service, state, cfg):
    """Prepare clusters: build descendants map, decide LLM vs fast path, expand with descendants.
    Returns (clusters, top_level_id_set)."""
    from config import AppConfig

    node_map = {n.id: n for n in graph.nodes}
    top_level_id_set = {n.id for n in top_level_nodes}

    # Build descendants map
    descendants_map = {}
    for tl_node in top_level_nodes:
        descendants_map[tl_node.id] = _collect_all_descendants(tl_node.id, node_map)

    # Decide clustering strategy
    max_top_level = AppConfig.MAX_TOP_LEVEL_NODES
    use_llm = len(top_level_nodes) > max_top_level

    if not use_llm:
        logger.info(
            f"diverge_graph_abstract: {len(top_level_nodes)} top-level nodes <= {max_top_level}, "
            f"skipping LLM abstraction"
        )
        clusters = [
            {"abstract_label": n.label, "member_node_ids": [n.id]}
            for n in top_level_nodes
        ]
    else:
        clusters = await _cluster_top_level_nodes_llm(llm_service, top_level_nodes, state, cfg)

    # Expand clusters with descendants
    _expand_clusters_with_descendants(clusters, descendants_map, top_level_id_set)

    # Handle orphan nodes
    orphan_ids = _find_orphan_ids(graph.nodes, top_level_id_set, descendants_map)
    if orphan_ids:
        logger.info(f"diverge_graph_abstract: {len(orphan_ids)} orphan nodes found, creating '其它' cluster")
        clusters.append({"abstract_label": "其它", "member_node_ids": orphan_ids})

    return clusters, top_level_id_set


async def _diverge_graph_abstract_executor(state, llm_service, kg_service, persist_service, ws_hub, merger, cfg):
    """发散轮→标准轮图谱归纳：仅对顶级节点（topic_root 直接子节点）聚类，
    子节点始终跟随其顶级祖先，保证图谱始终保持 DAG 结构。
    当顶级节点数 ≤ MAX_TOP_LEVEL_NODES 时跳过 LLM 归纳。"""
    session_id = state.get("session_id", "")
    graph = kg_service.get_graph()

    backup_filename = await _backup_diverge_graph(graph, session_id, persist_service)

    topic_root = next((n for n in graph.nodes if n.type == "topic"), None)
    if not topic_root:
        return {}

    node_map = {n.id: n for n in graph.nodes}
    top_level_ids = list(topic_root.children_ids)
    top_level_nodes = [node_map[nid] for nid in top_level_ids if nid in node_map]

    if not top_level_nodes:
        logger.info("diverge_graph_abstract: no top-level nodes found, skipping")
        return {}

    top_level_count = len(top_level_nodes)
    clusters, top_level_id_set = await _prepare_graph_clusters(
        graph, top_level_nodes, llm_service, state, cfg,
    )

    new_graph = _rewrite_graph_with_clusters(graph, clusters, top_level_id_set)
    kg_service.set_graph(new_graph)
    await persist_service.save_graph(new_graph)

    await ws_hub.broadcast({
        "type": "system_message",
        "data": {
            "action": "graph_abstracted",
            "clusters_count": len(clusters),
            "top_level_count": top_level_count,
            "used_llm": top_level_count > 6,  # Approximate; actual check in _prepare
            "backup_path": backup_filename,
        },
    })

    new_sorted_topics = _build_sorted_topics(new_graph.nodes)
    return {"knowledge_graph": new_graph.model_dump(), "sorted_topics": new_sorted_topics}


def make_diverge_graph_abstract_node(llm_service, kg_service, persist_service, ws_hub, merger, cfg):
    """发散轮结束后，将图谱中的细粒度节点进行语义聚类合并，生成标准轮用的精简图谱。
    Host通过调用 merge_cluster 工具逐组归纳，同时备份原始发散轮图谱到本地文件。"""

    async def diverge_graph_abstract(state: BrainStormState) -> Dict[str, Any]:
        return await _diverge_graph_abstract_executor(
            state, llm_service, kg_service, persist_service, ws_hub, merger, cfg
        )

    return diverge_graph_abstract


# ════════════════════════════════════════════════════════════════════════════
# 3. sort_topics 节点
# ════════════════════════════════════════════════════════════════════════════

def make_sort_topics_node():
    """对 sorted_topics 按图谱深度排序，初始化收敛阶段"""

    async def sort_topics(state: BrainStormState) -> Dict[str, Any]:
        topics = list(state.get("sorted_topics", []))
        config = state.get("config", {})
        traversal_order = config.get("eval_traversal_order", "bottom_up")
        graph_data = state.get("knowledge_graph", {})
        
        # 计算节点深度的辅助函数
        def calculate_node_depth(node_id: str, nodes_dict: dict, memo: dict = None) -> int:
            """计算节点在图谱中的深度（topic_root=0）"""
            if memo is None:
                memo = {}
            if node_id in memo:
                return memo[node_id]
            
            node = nodes_dict.get(node_id)
            if not node:
                return 0
            
            parent_ids = node.get("parent_ids", [])
            if not parent_ids:
                memo[node_id] = 0
                return 0
            
            max_parent_depth = max(
                calculate_node_depth(pid, nodes_dict, memo)
                for pid in parent_ids
            )
            depth = max_parent_depth + 1
            memo[node_id] = depth
            return depth
        
        # 构建节点映射
        nodes_dict = {n["id"]: n for n in graph_data.get("nodes", [])}
        depth_memo = {}
        
        # 计算每个论点的深度
        for topic in topics:
            if isinstance(topic, dict):
                topic["depth"] = calculate_node_depth(topic.get("id", ""), nodes_dict, depth_memo)
        
        # 根据遍历顺序排序
        # bottom_up(从下往上)=叶子节点先=深度降序，top_down(从上往下)=父节点先=深度升序
        reverse_order = traversal_order == "bottom_up"  # bottom_up=True → reverse=True(深度降序)
        topics.sort(key=lambda t: (t.get("depth", 0) if isinstance(t, dict) else 0, t.get("created_at", "") if isinstance(t, dict) else ""), reverse=reverse_order)
        
        logger.info(f"sort_topics: 遍历顺序={traversal_order} ({'从下往上(叶→父)' if reverse_order else '从上往下(父→叶)'})")
        
        return {
            "sorted_topics": topics,
            "current_macro_index": 0,
            "phase": "convergence",
        }

    return sort_topics
