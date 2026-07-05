"""
Agent 调用相关辅助函数 — 深挖与结构化输出的 LLM 交互逻辑。
"""
import json
import logging
from typing import Any, Dict, List, Optional

from config import prompt_config
from engine.context import build_tools, build_diverge_speak_tools, make_skill_tool_executor
from models.agent import AgentState

from .utils import _now

logger = logging.getLogger(__name__)


# ── 深挖文本中节点 ID 提取 ──────────────────────────────────────────


def _extract_node_id_from_text(text: str) -> Optional[str]:
    """从深挖自由文本中提取节点 ID。

    匹配模式：[node_xxxxxxxx] 或裸 node_xxxxxxxx。
    返回第一个匹配的非 topic_root ID，或 None。
    """
    import re
    matches = re.findall(r'\[?(node_[a-f0-9]{6,10})\]?', text)
    for m in matches:
        if m != "topic_root":
            return m
    return None


# ── 深挖工具定义 ────────────────────────────────────────────────────


def _build_deep_dive_tools() -> List[dict]:
    """深挖阶段工具：select_node + read_skill。"""
    return [
        {
            "type": "function",
            "function": {
                "name": "select_node",
                "description": "选择知识图谱中的一个节点进行深挖，并提交你的深挖思考。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "node_id": {
                            "type": "string",
                            "description": "选择深挖节点 ID（从知识图谱中选取）",
                        },
                        "reasoning": {
                            "type": "string",
                            "description": "简要说明为什么选择这个节点（1-2句话）",
                        },
                        "deep_dive": {
                            "type": "string",
                            "description": "对该节点的深度探索文本，自由发挥你的想法、联想、疑问或灵感",
                        },
                    },
                    "required": ["node_id", "reasoning", "deep_dive"],
                },
            },
        },
    ]


# ── 深挖阶段：提示词构建 ──────────────────────────────────────────────


def _build_deep_dive_prompt(
    agent: AgentState, state: Dict[str, Any],
    kg_tree_text: str, strategy: str,
) -> List[dict]:
    """构建深挖阶段的 system/user messages。"""
    topic = state["topic"]
    topic_description = state.get("topic_description", "")

    system_lines = [
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent.name, personality=agent.personality
        ),
    ]
    if agent.skills_manifest:
        system_lines.append(
            prompt_config.SKILLS_MANIFEST_HEADER.format(manifest=agent.skills_manifest)
        )
        system_lines.append(prompt_config.SKILLS_TOOL_INSTRUCTION)
    if topic_description:
        system_lines.append(f"【主题描述】{topic_description}")
    if strategy == "deep_cultivate":
        system_lines.append(prompt_config.DIVERGE_THINKING_RULES_DEEPEN)
    else:
        system_lines.append(prompt_config.DIVERGE_THINKING_RULES_BROADEN)
    system_lines.append(prompt_config.ANTI_CONFORMITY_HINT)

    if strategy == "deep_cultivate":
        user_instruction = prompt_config.DIVERGE_DEEP_DIVE_INSTRUCTION_DEEPEN.format(
            topic=topic, topic_description=topic_description, kg_tree=kg_tree_text,
        )
    else:
        user_instruction = prompt_config.DIVERGE_DEEP_DIVE_INSTRUCTION_BROADEN.format(
            topic=topic, topic_description=topic_description, kg_tree=kg_tree_text,
        )

    return [
        {"role": "user", "content": user_instruction},
        {"role": "system", "content": "\n".join(system_lines)},
    ]


# ── 深挖阶段：解析 selections ────────────────────────────────────────


def _parse_deep_dive_selections(
    selections: List[Dict[str, str]], combined_content: str,
    agent: AgentState, state: Dict[str, Any],
    strategy: str, kg_service,
) -> List[Dict[str, str]]:
    """当 Agent 未通过工具调用 select_node 时，从文本回退解析 selections。"""
    if selections:
        return selections

    parsed_id = _extract_node_id_from_text(combined_content)
    if parsed_id and kg_service:
        kg_nodes = kg_service.get_graph().nodes
        valid_ids = {n.id for n in kg_nodes if n.type != "topic"}
        if parsed_id in valid_ids:
            selections.append({
                "id": parsed_id, "reasoning": "",
                "deep_dive": combined_content, "label": "",
            })
            logger.info(
                f"deep_dive: agent {agent.id} did not call select_node, "
                f"parsed {parsed_id} from text"
            )

    if not selections and strategy == "deep_cultivate":
        logger.warning(f"deep_dive: agent {agent.id} did not select a node, using topic_root")
        selections.append({
            "id": "topic_root", "reasoning": "",
            "deep_dive": combined_content, "label": state.get("topic", ""),
        })
    if not selections:
        logger.info(f"deep_dive: agent {agent.id} chose free-thinking mode (no node selected)")
    return selections


# ── 深挖阶段：构建展示内容 ──────────────────────────────────────────────


def _build_deep_dive_display(selections: List[Dict[str, str]], combined_content: str) -> str:
    """从 selections 构建给前端广播的展示文本。"""
    if selections:
        display_parts = []
        for i, sel in enumerate(selections, 1):
            prefix = f"[{i}] " if len(selections) > 1 else ""
            display_parts.append(
                f"{prefix}【深挖节点】{sel['label']}\n"
                f"{prefix}【选择理由】{sel['reasoning']}\n\n"
                f"{sel['deep_dive']}"
            )
        return "\n\n---\n\n".join(display_parts)
    return f"【自由发散】\n\n{combined_content}"


# ── 深挖阶段：Agent 调用（主入口）─────────────────────────────────────


async def _call_deep_dive_agent(
    state: Dict[str, Any], llm_service, ws_hub, log_service,
    agent: AgentState, div_round: int, kg_tree_text: str,
    kg_service=None,
    strategy: str = "diverge",
) -> Optional[Dict[str, Any]]:
    """深挖阶段：Agent 从 KG 中选择一个节点进行深挖，输出自由文本。"""
    try:
        messages = _build_deep_dive_prompt(agent, state, kg_tree_text, strategy)
        tools = build_tools() + _build_deep_dive_tools()
        skill_executor = make_skill_tool_executor(agent.agent_dir)

        selections: List[Dict[str, str]] = []
        max_selections = 2 if strategy == "deep_cultivate" else 1

        async def tool_executor(tool_name: str, args: dict) -> str:
            nonlocal selections
            if tool_name == "select_node":
                if len(selections) >= max_selections:
                    return json.dumps(
                        {"status": "error", "message": f"最多只能选择 {max_selections} 个节点"},
                        ensure_ascii=False,
                    )
                selections.append({
                    "id": args.get("node_id", ""),
                    "reasoning": args.get("reasoning", ""),
                    "deep_dive": args.get("deep_dive", ""),
                    "label": "",
                })
                return json.dumps({"status": "ok", "node_id": args.get("node_id", "")}, ensure_ascii=False)
            return skill_executor(tool_name, args)

        content = await _run_deep_dive_llm(
            messages, agent, llm_service, tools, tool_executor,
        )

        deep_dive_parts = [s["deep_dive"] for s in selections if s["deep_dive"]]
        combined_content = "\n\n".join(deep_dive_parts) if deep_dive_parts else content

        selections = _parse_deep_dive_selections(
            selections, combined_content, agent, state, strategy, kg_service,
        )

        if kg_service:
            kg_node_map = {n.id: n.label for n in kg_service.get_graph().nodes}
            for sel in selections:
                if not sel["label"]:
                    sel["label"] = kg_node_map.get(sel["id"], "")

        display_content = _build_deep_dive_display(selections, combined_content)

        await ws_hub.broadcast({
            "type": "agent_action",
            "data": {
                "agent_id": agent.id,
                "agent_name": agent.name,
                "avatar": agent.avatar_url,
                "action": "think",
                "content": display_content,
                "round": div_round,
                "timestamp": _now(),
                "deep_dive_node_id": selections[0]["id"] if selections else "",
                "deep_dive_node_label": selections[0]["label"] if selections else "（自由发散）",
            },
        })
        await log_service.log_action(agent.id, "deep_dive", display_content, div_round)

        return {
            "content": combined_content,
            "agent_id": agent.id,
            "agent_name": agent.name,
            "selections": selections,
            "selected_node_id": selections[0]["id"] if selections else "",
            "selected_node_label": selections[0]["label"] if selections else "",
        }
    except Exception as e:
        logger.error(f"deep_dive failed for {agent.id}: {e}")
        return None


async def _run_deep_dive_llm(
    messages: List[dict], agent: AgentState,
    llm_service, tools: List[dict], tool_executor,
) -> str:
    """执行深挖阶段的 LLM 调用并返回文本内容。"""
    from services.tool_runner import ToolCallRunner
    runner = ToolCallRunner(llm_service=llm_service, max_loops=5, max_tool_retries=3)
    persona_reminder = (
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent.name, personality=agent.personality
        )
        + prompt_config.ANTI_CONFORMITY_HINT
    )
    return await runner.run(
        messages, agent.llm_params, tools, tool_executor,
        caller=f"deep_dive:{agent.id}",
        system_prompt_after_tools=persona_reminder,
    )


# ── 格式化输出阶段：提示词构建 ──────────────────────────────────────────


def _build_diverge_system_lines(
    agent: AgentState, state: Dict[str, Any],
    is_launch_round: bool, strategy: str,
    max_original: int, max_derivative: int,
) -> List[str]:
    """构建格式化输出阶段的 system prompt 行列表。"""
    config_data = state.get("config", {})
    baseline_mode = config_data.get("baseline_mode", False)
    topic_description = state.get("topic_description", "")

    system_lines = [
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent.name, personality=agent.personality
        ),
    ]
    if agent.skills_manifest:
        system_lines.append(
            prompt_config.SKILLS_MANIFEST_HEADER.format(manifest=agent.skills_manifest)
        )
        system_lines.append(prompt_config.SKILLS_TOOL_INSTRUCTION)
    if topic_description:
        system_lines.append(f"【主题描述】{topic_description}")

    if baseline_mode:
        system_lines.append(
            "\n【Baseline模式规则】请提交最多3个观点。\n"
            "观点类型（source_type）由你自行决定，可以是原创(original)或基于已有知识图谱节点的衍生(derivative)。\n"
            "请使用 submit_viewpoints 工具提交你的观点。"
        )
    elif is_launch_round:
        system_lines.append(prompt_config.DIVERGE_LAUNCH_RULES)
    elif strategy == "deep_cultivate":
        system_lines.append(
            prompt_config.build_deep_cultivate_strategy_rules(max_derivative, max_original)
        )
    else:
        system_lines.append(
            prompt_config.build_diverge_strategy_rules(max_original, max_derivative)
        )
    return system_lines


def _build_diverge_user_instruction(
    state: Dict[str, Any], deep_dive_text: str,
    is_launch_round: bool, strategy: str,
    kg_tree_text: str, max_original: int, max_derivative: int,
) -> str:
    """构建格式化输出阶段的 user instruction。"""
    topic = state["topic"]
    topic_description = state.get("topic_description", "")
    config_data = state.get("config", {})
    baseline_mode = config_data.get("baseline_mode", False)

    if baseline_mode:
        return (
            "当前处于头脑风暴的发散轮。\n\n"
            "讨论主题：{topic}\n"
            "主题描述：{topic_description}\n\n"
            "【当前知识图谱】\n{kg_tree}\n\n"
            "请根据你的人设和专业背景，提出最多3个观点。\n"
            "类型自选（原创或衍生均可）。\n"
            "请使用 submit_viewpoints 工具提交。"
        ).format(
            topic=topic, topic_description=topic_description,
            kg_tree=kg_tree_text or "（暂无节点）",
        )
    if is_launch_round:
        return prompt_config.DIVERGE_LAUNCH_INSTRUCTION.format(
            topic=topic, topic_description=topic_description,
        )
    if strategy == "deep_cultivate":
        return prompt_config.build_diverge_speak_instruction_deepen(
            topic=topic,
            deep_dive_text=deep_dive_text or "（无深挖内容）",
            kg_tree=kg_tree_text or "（暂无节点）",
            max_derivative=max_derivative, max_original=max_original,
        )
    return prompt_config.build_diverge_speak_instruction_broaden(
        topic=topic,
        deep_dive_text=deep_dive_text or "（无深挖内容）",
        kg_tree=kg_tree_text or "（暂无节点）",
        max_original=max_original, max_derivative=max_derivative,
    )


# ── 格式化输出阶段：LLM 调用 ──────────────────────────────────────────


async def _run_diverge_llm(
    messages: List[dict], agent: AgentState,
    llm_service, tools: List[dict], tool_executor,
):
    """执行格式化输出阶段的 LLM 调用，返回 conversation_messages。"""
    from services.tool_runner import ToolCallRunner
    runner = ToolCallRunner(llm_service=llm_service, max_loops=5, max_tool_retries=3)
    persona_reminder = (
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent.name, personality=agent.personality
        )
        + prompt_config.ANTI_CONFORMITY_HINT
    )
    _, conversation_messages = await runner.run_with_messages(
        messages, agent.llm_params, tools, tool_executor,
        caller=f"diverge_speak:{agent.id}",
        system_prompt_after_tools=persona_reminder,
    )
    return conversation_messages


# ── 格式化输出阶段：结果构建 ──────────────────────────────────────────


def _build_diverge_content(viewpoints: List[dict]) -> str:
    """从 viewpoints 构建展示文本。"""
    content_parts = []
    for v in viewpoints:
        content_parts.append(f"【{v['label']}】\n{v['description']}")
        source_type = v.get("source_type", "original")
        if source_type == "original":
            content_parts.append("来源：原创")
        elif source_type == "derivative":
            content_parts.append("来源：衍生")
        content_parts.append("")
    return "\n".join(content_parts).strip()


# ── 格式化输出阶段：Agent 调用（主入口）─────────────────────────────────


async def _finalize_diverge_result(
    agent: AgentState, viewpoints: List[dict], content: str,
    conversation_messages, ws_hub, log_service, div_round: int,
) -> Dict[str, Any]:
    """广播 speak 事件、记录日志，并返回结果字典。"""
    await ws_hub.broadcast({
        "type": "agent_action",
        "data": {
            "agent_id": agent.id,
            "agent_name": agent.name,
            "avatar": agent.avatar_url,
            "action": "speak",
            "content": content,
            "round": div_round,
            "timestamp": _now(),
        },
    })
    await log_service.log_action(agent.id, "diverge_speak", content, div_round)
    return {
        "viewpoints": viewpoints,
        "agent_id": agent.id,
        "agent_name": agent.name,
        "content": content,
        "conversation_messages": conversation_messages,
    }


async def _call_diverge_agent(
    state: Dict[str, Any], llm_service, ws_hub, log_service,
    agent: AgentState, div_round: int,
    deep_dive_text: str = "",
    is_launch_round: bool = False,
    strategy: str = "diverge",
    kg_tree_text: str = "",
    max_original: int = 2,
    max_derivative: int = 1,
) -> Optional[Dict[str, Any]]:
    """格式化输出阶段：Agent 通过 function calling 提交结构化观点。
    baseline 模式：最多3个观点，不区分类型/策略/启航轮。
    正常模式：启航轮3个原创观点；深挖轮根据策略配置观点类型配比。"""
    try:
        system_lines = _build_diverge_system_lines(
            agent, state, is_launch_round, strategy, max_original, max_derivative,
        )
        user_instruction = _build_diverge_user_instruction(
            state, deep_dive_text, is_launch_round, strategy,
            kg_tree_text, max_original, max_derivative,
        )
        messages = [
            {"role": "user", "content": user_instruction},
            {"role": "system", "content": "\n".join(system_lines)},
        ]

        config_data = state.get("config", {})
        baseline_mode = config_data.get("baseline_mode", False)
        tools = build_diverge_speak_tools(
            max_original=max_original, max_derivative=max_derivative,
            strategy=strategy, baseline_mode=baseline_mode,
        ) + build_tools()

        viewpoints_result = {"captured": []}
        skill_executor = make_skill_tool_executor(agent.agent_dir)

        async def tool_executor(tool_name: str, args: dict) -> str:
            if tool_name == "submit_viewpoints":
                viewpoints_result["captured"] = args.get("viewpoints", [])
                return json.dumps(
                    {"status": "ok", "count": len(viewpoints_result["captured"])},
                    ensure_ascii=False,
                )
            return skill_executor(tool_name, args)

        conversation_messages = await _run_diverge_llm(
            messages, agent, llm_service, tools, tool_executor,
        )

        viewpoints = viewpoints_result["captured"]
        if not viewpoints:
            logger.warning(f"diverge_speak returned 0 viewpoints for {agent.id}")
            return None

        for v in viewpoints:
            v["source_agent"] = agent.name
            v["quote"] = ""

        content = _build_diverge_content(viewpoints)

        return await _finalize_diverge_result(
            agent, viewpoints, content,
            conversation_messages, ws_hub, log_service, div_round,
        )
    except Exception as e:
        logger.error(f"diverge_speak failed for {agent.id}: {e}")
        return None
