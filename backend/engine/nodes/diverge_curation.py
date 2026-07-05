"""
策展相关 — 主持人精选、两阶段流水线、图谱构建、最终提取。
"""
import json
import logging
from typing import Any, Dict, List

from config import prompt_config, AppConfig
from engine.context import build_curation_tools, make_skill_tool_executor, _dedup_same_round

logger = logging.getLogger(__name__)


# ── 阶段 3：代码驱动的建图 ─────────────────────────────────────────────


async def _run_phase_3(
    state: Dict[str, Any],
    kg_service, merger, ws_hub,
    turn_id: str, current_speeches,
    viewpoints: List[dict],
    deep_dives: List[dict],
) -> List[Dict[str, Any]]:
    """阶段 3：代码驱动的建图。

    parent 解析规则：
    - original -> topic_root（parent 留空）
    - derivative -> 深挖选中的节点
    """
    from engine.context import make_add_node_executor

    add_node_executor = make_add_node_executor(
        kg_service, merger, ws_hub, turn_id=turn_id,
        current_speeches=current_speeches,
    )

    agent_to_deep_dive = _index_deep_dives_by_agent(deep_dives)
    graph_changes = []

    for idx, v in enumerate(viewpoints):
        parent_text = _resolve_parent_for_viewpoint(v, agent_to_deep_dive)
        args = {
            "label": v["label"],
            "description": v["description"],
            "parent": parent_text,
            "source_agent": v.get("source_agent", ""),
            "quote": v.get("quote", ""),
        }
        try:
            result = await add_node_executor(args)
            result_dict = json.loads(result) if isinstance(result, str) else result
            graph_changes.append({"tool_name": "add_node", "result": result_dict})
        except Exception as e:
            logger.error(f"Phase 3 add_node failed for viewpoint [{idx}] {v['label']}: {e}")

    return graph_changes


def _index_deep_dives_by_agent(deep_dives: List[dict]) -> Dict[str, dict]:
    """构建 agent_name -> deep_dive 映射。"""
    mapping: Dict[str, dict] = {}
    for d in deep_dives:
        mapping[d.get("agent_name", "")] = d
    return mapping


def _resolve_parent_for_viewpoint(v: dict, agent_to_deep_dive: Dict[str, dict]) -> str:
    """解析 viewpoint 的 parent 节点文本。"""
    source_type = v.get("source_type", "original")
    if source_type != "derivative":
        return ""

    explicit_parent = v.get("parent_node_id", "")
    if explicit_parent:
        return explicit_parent

    source_agent = v.get("source_agent", "")
    deep_dive = agent_to_deep_dive.get(source_agent)
    if deep_dive:
        return deep_dive.get("selected_node_label", "")

    logger.warning(
        f"Derivative viewpoint from {source_agent} has no parent_node_id "
        f"and no matching deep-dive, falling back to topic_root"
    )
    return ""


# ── 主持人精选（启航轮专用）────────────────────────────────────────────


def _build_curation_messages(
    state: Dict[str, Any], viewpoints: List[dict], max_nodes: int,
) -> List[dict]:
    """构建主持人精选的 messages。"""
    lines = []
    for i, v in enumerate(viewpoints):
        agent = v.get("source_agent", "未知")
        lines.append(
            f"[{i}] 【{v['label']}】\n"
            f"    {v['description']}\n"
            f"    提出者: {agent}"
        )
    viewpoints_text = "\n".join(lines)

    user_instruction = prompt_config.HOST_CURATION_INSTRUCTION.format(
        topic=state.get("topic", ""),
        viewpoints_list=viewpoints_text,
        max_nodes=max_nodes,
    )
    system_prompt = "你是一位经验丰富的头脑风暴主持人，善于从众多想法中识别最有价值的方向。"

    return [
        {"role": "user", "content": user_instruction},
        {"role": "system", "content": system_prompt},
    ]


def _parse_curation_selections(
    selected_ids: list, viewpoints: List[dict], max_nodes: int,
) -> List[dict]:
    """将主持人选择的 ID 映射回 viewpoint 对象。"""
    if not selected_ids:
        logger.warning("Host curation returned empty selection, keeping first max_nodes")
        return viewpoints[:max_nodes]

    id_to_viewpoint = {}
    for i, v in enumerate(viewpoints):
        id_to_viewpoint[str(i)] = v
        if "id" in v:
            id_to_viewpoint[v["id"]] = v

    curated = [id_to_viewpoint[sid] for sid in selected_ids if sid in id_to_viewpoint]

    if not curated:
        logger.warning("Host curation selected IDs not found, keeping first max_nodes")
        return viewpoints[:max_nodes]

    logger.info(f"Host curation: {len(viewpoints)} -> {len(curated)} viewpoints selected")
    return curated


async def _run_host_curation(
    llm_service, state: Dict[str, Any],
    viewpoints: List[dict], max_nodes: int,
) -> List[dict]:
    """主持人从候选论点中精选最有价值的若干个。

    Returns:
        精选后的 viewpoints 列表。
    """
    from services.tool_runner import ToolCallRunner
    from models.agent import LLMParams

    messages = _build_curation_messages(state, viewpoints, max_nodes)
    tools = build_curation_tools()
    selections_result = {"captured": []}

    async def tool_executor(tool_name: str, args: dict) -> str:
        if tool_name == "submit_selections":
            selections_result["captured"] = args.get("selected_ids", [])
            return json.dumps(
                {"status": "ok", "count": len(selections_result["captured"])},
                ensure_ascii=False,
            )
        return f"[Error] Unknown tool: {tool_name}"

    host_params = LLMParams(temperature=0.3, top_p=0.9)
    try:
        runner = ToolCallRunner(llm_service=llm_service, max_loops=3, max_tool_retries=3)
        await runner.run(
            messages, host_params, tools, tool_executor,
            caller="host_curation",
        )
    except Exception as e:
        logger.error(f"Host curation LLM call failed: {e}")
        return viewpoints[:max_nodes]

    return _parse_curation_selections(
        selections_result["captured"], viewpoints, max_nodes,
    )


# ── 两阶段主持人提炼流水线 ──────────────────────────────────────────────


async def _run_two_phase_pipeline(
    state: Dict[str, Any],
    llm_service, kg_service, merger, ws_hub, turn_id: str,
    current_speeches,
    deep_dives: List[dict],
    is_launch_round: bool = False,
) -> List[Dict[str, Any]]:
    """两阶段主持人提炼流水线（启航轮增加主持人精选步骤）。

    阶段 1: 同轮去重（代码 + merger）
    [启航轮] 主持人精选（去重后 > MAX_LAUNCH_NODES 时触发）
    阶段 3: 图谱构建（代码 + add_node）
    """
    viewpoints = _collect_viewpoints_from_speeches(current_speeches)
    if not viewpoints:
        logger.info("No viewpoints found in current_speeches, skipping remaining phases")
        return []

    viewpoints = await _dedup_same_round(viewpoints, merger)

    if is_launch_round and len(viewpoints) > AppConfig.MAX_LAUNCH_NODES:
        logger.info(
            f"Launch round curation: {len(viewpoints)} viewpoints > "
            f"{AppConfig.MAX_LAUNCH_NODES}, invoking host curation"
        )
        viewpoints = await _run_host_curation(
            llm_service, state, viewpoints, AppConfig.MAX_LAUNCH_NODES,
        )

    graph_changes = await _run_phase_3(
        state, kg_service, merger, ws_hub,
        turn_id, current_speeches, viewpoints, deep_dives,
    )
    return graph_changes


def _collect_viewpoints_from_speeches(current_speeches: List[dict]) -> List[dict]:
    """从 speeches 中收集所有 viewpoints，补全缺失字段。"""
    viewpoints = []
    for speech in current_speeches:
        for v in speech.get("viewpoints", []):
            if "source_agent" not in v:
                v["source_agent"] = speech.get("agent_name", "")
            if "quote" not in v:
                v["quote"] = ""
            viewpoints.append(v)
    return viewpoints


# ── 最终提取 ──────────────────────────────────────────────────────────


async def _finalize_host_extract(
    kg_service, ws_hub, log_service,
    session_id: str, div_round: int, graph_changes: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Log, broadcast, and compute the final kg_node_count for host extract."""
    if graph_changes:
        await log_service.log_action(
            "host", "diverge_host_extract",
            f"提炼了{len(graph_changes)}个观点到知识图谱",
            div_round,
        )

    await ws_hub.broadcast_host_extract_done(session_id, node_count=len(graph_changes))

    await ws_hub.broadcast({
        "type": "system_message",
        "data": {
            "action": "host_extract",
            "round": div_round,
            "nodes_added": len(graph_changes),
        },
    })

    updated_nodes = kg_service.get_graph().nodes
    kg_node_count = len([n for n in updated_nodes if n.type != "topic"])

    return {"kg_node_count": kg_node_count}


async def _diverge_host_extract_executor(
    state, llm_service, kg_service, ws_hub, log_service, merger, cfg,
):
    """主持人提取的顶层 executor。"""
    current_speeches = state.get("current_speeches", [])
    if not current_speeches:
        return {}

    div_round = state.get("div_round", 1)
    session_id = state.get("session_id", "")
    turn_id = f"diverge_round_{div_round}"
    deep_dives = state.get("_current_round_deep_dives", [])

    await ws_hub.broadcast_host_extracting(session_id)

    baseline_mode = state.get("config", {}).get("baseline_mode", False)
    is_launch_round = (not baseline_mode) and div_round <= 1

    graph_changes = await _run_two_phase_pipeline(
        state, llm_service, kg_service, merger, ws_hub, turn_id,
        current_speeches, deep_dives, is_launch_round,
    )

    return await _finalize_host_extract(
        kg_service, ws_hub, log_service, session_id, div_round, graph_changes,
    )
