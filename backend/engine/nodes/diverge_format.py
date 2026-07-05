"""
发言组装与格式化 — KG 树文本、ACD 计算、深挖结果组装、Speech 构建。
"""
import logging
from typing import Any, Dict, List, Optional

from models.agent import AgentState
from models.session import Speech

from .utils import _now

logger = logging.getLogger(__name__)


# ── 知识图谱树构建 ────────────────────────────────────────────────────


def _append_tree_lines(lines, node, node_map, children_map, depth):
    indent = "  " * depth
    children = children_map.get(node.id, [])
    child_count = len(children)
    desc = node.description or ""
    if len(desc) > 80:
        desc = desc[:80] + "..."
    lines.append(
        f"{indent}- [{node.id}] {node.label}（子节点数: {child_count}）"
    )
    if desc:
        lines.append(f"{indent}  {desc}")
    for child in children:
        _append_tree_lines(lines, child, node_map, children_map, depth + 1)


def _build_kg_tree_text(kg_service) -> str:
    """构建知识图谱树状文本，展示父子关系和直接子节点数量。
    用于深挖阶段让 Agent 浏览并选择节点。"""
    nodes = kg_service.get_graph().nodes
    non_topic = [n for n in nodes if n.type != "topic"]
    if not non_topic:
        return "（暂无节点）"

    children_map: Dict[str, List] = {}
    node_map: Dict[str, Any] = {}
    for n in non_topic:
        node_map[n.id] = n
        for pid in (n.parent_ids or []):
            children_map.setdefault(pid, []).append(n)

    lines = []
    for n in non_topic:
        is_root_child = "topic_root" in (n.parent_ids or [])
        is_orphan = not n.parent_ids and n.id != "topic_root"
        if is_root_child or is_orphan:
            _append_tree_lines(lines, n, node_map, children_map, depth=0)

    return "\n".join(lines)


# ── ACD（平均链深度）计算 ───────────────────────────────────────────


def _calculate_acd(state: Dict[str, Any]) -> float:
    """计算知识图谱的平均链深度（Average Chain Depth）。

    BFS 从 topic_root 出发，通过 has_subtopic 边（parent_ids/children_ids）遍历。
    topic_root 直接子节点深度为 1，更深层节点深度 = 父节点深度 + 1。
    ACD = 所有非根节点深度的平均值。节点不足时返回 0.0。
    """
    kg_data = state.get("knowledge_graph", {})
    nodes = kg_data.get("nodes", [])
    if not nodes:
        return 0.0

    node_map = {n.get("id", ""): n for n in nodes}
    children_map: Dict[str, List[str]] = {}
    for n in nodes:
        for pid in (n.get("parent_ids", []) or []):
            children_map.setdefault(pid, []).append(n.get("id", ""))

    depths: List[int] = []
    queue: List[tuple] = []
    for child_id in children_map.get("topic_root", []):
        queue.append((child_id, 1))

    while queue:
        node_id, depth = queue.pop(0)
        if node_id not in node_map:
            continue
        depths.append(depth)
        for child_id in children_map.get(node_id, []):
            queue.append((child_id, depth + 1))

    if not depths:
        return 0.0
    return sum(depths) / len(depths)


# ── 深挖结果组装 ──────────────────────────────────────────────────────


def _assemble_deep_dives(
    results: List[Optional[Dict[str, Any]]], state: Dict[str, Any],
) -> Dict[str, Any]:
    """处理深挖结果，存入 state 供格式化输出阶段使用。
    每个 Agent 的多个选择会被展开为独立的 deep dive 条目。"""
    new_dives = []
    for r in results:
        if r is None:
            continue
        for sel in r.get("selections", []):
            new_dives.append({
                "agent_id": r["agent_id"],
                "agent_name": r["agent_name"],
                "content": sel.get("deep_dive", r.get("content", "")),
                "selected_node_id": sel.get("id", ""),
                "selected_node_label": sel.get("label", ""),
                "timestamp": _now(),
            })

    return {
        "_current_round_deep_dives": new_dives,
    }


# ── Speech 构建辅助 ──────────────────────────────────────────────────


def _get_speech_limits(state: Dict[str, Any], div_round: int) -> tuple:
    """根据模式与策略计算 max_orig / max_deriv 限制。"""
    config_data = state.get("config", {})
    baseline_mode = config_data.get("baseline_mode", False)
    strategy = state.get("div_strategy", "diverge")
    is_launch_round = div_round <= 1

    if baseline_mode:
        return 3, 3  # 不区分类型，总共最多3个
    if is_launch_round:
        return 3, 0  # 启航轮固定 3 原创
    if strategy == "deep_cultivate":
        return (
            config_data.get("deep_cultivate_max_original", 1),
            config_data.get("deep_cultivate_max_derivative", 2),
        )
    return (
        config_data.get("diverge_max_original", 2),
        config_data.get("diverge_max_derivative", 1),
    )


def _truncate_viewpoints(
    viewpoints: List[dict], baseline_mode: bool,
    max_orig: int, max_deriv: int,
) -> List[dict]:
    """按 source_type 分组截断 viewpoints。"""
    if baseline_mode:
        return viewpoints[:3]

    truncated = []
    orig_count = 0
    deriv_count = 0
    for v in viewpoints:
        st = v.get("source_type", "original")
        if st == "original":
            if max_orig <= 0 or orig_count >= max_orig:
                continue
            orig_count += 1
        elif st == "derivative":
            if max_deriv <= 0 or deriv_count >= max_deriv:
                continue
            deriv_count += 1
        truncated.append(v)
    return truncated


def _build_speech_content(truncated: List[dict]) -> str:
    """从截断后的 viewpoints 构建展示文本。"""
    content_parts = []
    for v in truncated:
        content_parts.append(f"【{v['label']}】\n{v['description']}")
        source_type = v.get("source_type", "original")
        if source_type == "original":
            content_parts.append("来源：原创")
        elif source_type == "derivative":
            content_parts.append("来源：衍生")
        content_parts.append("")
    return "\n".join(content_parts).strip()


# ── 格式化输出阶段：Speech 组装 ────────────────────────────────────────


def _assemble_diverge_speeches(
    results: List[Optional[Dict[str, Any]]], agents: List[AgentState],
    state: Dict[str, Any], div_round: int,
) -> Dict[str, Any]:
    """处理结构化输出结果，构建 Speech 对象。
    baseline 模式：总共最多截断3个，不区分 source_type。
    正常模式：按 source_type 分组截断（代码级硬限制）。"""
    config_data = state.get("config", {})
    baseline_mode = config_data.get("baseline_mode", False)
    max_orig, max_deriv = _get_speech_limits(state, div_round)

    new_ideas = [r for r in results if r is not None]
    new_speeches = []

    for r in new_ideas:
        truncated = _truncate_viewpoints(
            r.get("viewpoints", []), baseline_mode, max_orig, max_deriv,
        )
        if not truncated:
            logger.warning(f"All viewpoints truncated for {r.get('agent_name', '?')}, skipping")
            continue

        content = _build_speech_content(truncated)
        sp = Speech(
            agent_id=r["agent_id"],
            agent_name=next((a.name for a in agents if a.id == r["agent_id"]), ""),
            content=content,
            viewpoints=truncated,
            round=div_round,
            timestamp=_now(),
        )
        new_speeches.append(sp.model_dump())

    return {
        "current_speeches": state.get("current_speeches", []) + new_speeches,
    }
