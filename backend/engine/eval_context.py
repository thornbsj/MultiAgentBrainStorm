"""
评估阶段（evaluation phase）上下文构建函数 — 从 context.py 拆分。
"""
import json
from typing import Any, Callable, Dict, List

from config import prompt_config
from models.agent import AgentState


def build_dimension_descriptions(dimensions: list, for_scoring: bool = True) -> str:
    """根据维度列表生成 prompt 中的维度说明文本"""
    lines = []
    for i, d in enumerate(dimensions, 1):
        if for_scoring:
            lines.append(f"- {d.label}({d.key})：{d.description}")
        else:
            lines.append(f"{i}. {d.label}({d.key})：{d.description}")
    return "\n".join(lines)


def _build_agent_messages(
    agent_state: AgentState,
    user_content: str,
    agent_count: int = 1,
) -> List[Dict[str, str]]:
    """构建标准轮 [system, user] 消息对。将 persona + personal_content + anti_conformity 组装为系统消息。"""
    persona = prompt_config.PERSONA_TEMPLATE.format(
        name=agent_state.name, personality=agent_state.personality
    )
    anti_conformity = prompt_config.ANTI_CONFORMITY_HINT if agent_count > 1 else ""
    personal_content = agent_state.personal_content or ""
    system_content = prompt_config.STANDARD_AGENT_SYSTEM_TEMPLATE.format(
        persona=persona,
        personal_content=personal_content,
        anti_conformity=anti_conformity,
    )
    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content},
    ]


def _build_cluster_nodes_text(cluster_nodes: list) -> str:
    """格式化簇内节点列表文本"""
    return "\n".join(
        f"  - [{n.id}] {n.label}\n"
        f"    详情: {n.description or n.label}\n"
        f"    来源: {n.created_by}"
        for n in cluster_nodes
    )


def _build_conv_guidance(conv_guidance: str) -> str:
    """格式化标准轮指导语"""
    if conv_guidance and conv_guidance.strip():
        return f"【大方向指导】\n{conv_guidance.strip()}\n\n"
    return ""


# ════════════════════════════════════════════════════════════════════════════
# 按簇批量评估上下文构建函数
# ════════════════════════════════════════════════════════════════════════════

def build_cluster_discuss_context(
    cluster_label: str,
    cluster_nodes: list,  # List[GraphNode]
    cluster_relations_text: str,
    representative_text: str,
    agent_state: AgentState,
    cfg,
    dimensions: list,
    conv_guidance: str = "",
    agent_count: int = 2,
) -> List[Dict[str, str]]:
    """构建簇批量讨论上下文"""
    cluster_nodes_text = _build_cluster_nodes_text(cluster_nodes)
    dim_desc = build_dimension_descriptions(dimensions, for_scoring=False)
    conv_guidance_text = _build_conv_guidance(conv_guidance)

    # 构建父子关系结构段落（过滤后为空时整段省略）
    if cluster_relations_text:
        cluster_relations_section = f"【父子关系结构】\n{cluster_relations_text}\n\n"
    else:
        cluster_relations_section = ""

    if agent_count == 1:
        instruction_template = cfg.EVAL_CLUSTER_DISCUSS_INSTRUCTION_SINGLE
    else:
        instruction_template = cfg.EVAL_CLUSTER_DISCUSS_INSTRUCTION

    instruction = instruction_template.format(
        cluster_label=cluster_label,
        cluster_nodes_text=cluster_nodes_text,
        cluster_relations_section=cluster_relations_section,
        representative_text=representative_text,
        conv_guidance=conv_guidance_text,
        dimension_descriptions=dim_desc,
    )
    return _build_agent_messages(agent_state, instruction, agent_count=agent_count)


def build_cluster_scoring_context(
    cluster_label: str,
    cluster_nodes: list,
    representative_text: str,
    dimension_history_text: str,
    agent_state: AgentState,
    cfg,
    dimensions: list,
    conv_guidance: str = "",
) -> List[Dict[str, str]]:
    """构建簇批量打分上下文"""
    cluster_nodes_text = "\n".join(
        f"  - [{n.id}] {n.label}\n"
        f"    详情: {n.description or n.label}"
        for n in cluster_nodes
    )
    dim_desc = build_dimension_descriptions(dimensions, for_scoring=True)
    conv_guidance_text = _build_conv_guidance(conv_guidance)

    instruction = cfg.EVAL_CLUSTER_SCORING_INSTRUCTION.format(
        cluster_label=cluster_label,
        cluster_nodes_text=cluster_nodes_text,
        representative_text=representative_text,
        dimension_history_text=dimension_history_text,
        conv_guidance=conv_guidance_text,
        dimension_descriptions=dim_desc,
    )
    return _build_agent_messages(agent_state, instruction)


def build_cluster_representative_context(
    cluster_label: str,
    cluster_nodes_scores_text: str,
    cfg,
) -> List[Dict[str, str]]:
    """构建代表性节点选择上下文"""
    instruction = cfg.EVAL_CLUSTER_REPRESENTATIVE_INSTRUCTION.format(
        cluster_label=cluster_label,
        cluster_nodes_scores_text=cluster_nodes_scores_text,
    )
    return [
        {"role": "system", "content": cfg.HOST_DECIDE_SYSTEM},
        {"role": "user", "content": instruction},
    ]


def build_cluster_abstract_context(
    cluster_label: str,
    cluster_nodes: list,
    discussion_speeches: str,
    agent_state: AgentState,
    cfg,
    conv_guidance: str = "",
) -> List[Dict[str, str]]:
    """构建Agent复用性总结上下文"""
    cluster_nodes_text = "\n".join(
        f"  - [{n.id}] {n.label}\n"
        f"    详情: {n.description or n.label}"
        for n in cluster_nodes
    )
    conv_guidance_text = _build_conv_guidance(conv_guidance)

    instruction = cfg.EVAL_CLUSTER_ABSTRACT_INSTRUCTION.format(
        cluster_label=cluster_label,
        cluster_nodes_text=cluster_nodes_text,
        conv_guidance=conv_guidance_text,
        discussion_speeches=discussion_speeches,
    )
    return _build_agent_messages(agent_state, instruction)


def build_cluster_merge_context(
    cluster_label: str,
    cluster_nodes: list,
    agent_abstractions: List[Dict[str, Any]],
    cluster_scores: List[Dict[str, Any]],
    cfg,
    agent_count: int = 2,
) -> List[Dict[str, str]]:
    """构建主持人复用性合并上下文"""
    cluster_nodes_text = "\n".join(
        f"  - [{n.id}] {n.label}\n"
        f"    详情: {n.description or n.label}"
        for n in cluster_nodes
    )
    # 组装各Agent复用性总结
    abstractions_text = "\n".join(
        f"- {a.get('agent_name', '')}: " +
        "; ".join(
            f"[{ab.get('node_id', '')}] {ab.get('abstraction', '')}"
            for ab in a.get('abstractions', [])
        )
        for a in agent_abstractions
    ) if agent_abstractions else "（无）"
    # 组装分数摘要
    scores_text = "\n".join(
        f"  [{s.get('node_id', '')}] {s.get('dimension', '')}: {s.get('score', 0)}分"
        for s in cluster_scores
    ) if cluster_scores else "（无）"

    # Select prompt template based on agent count
    if agent_count == 1:
        instruction_template = cfg.EVAL_CLUSTER_MERGE_INSTRUCTION_SINGLE
    else:
        instruction_template = cfg.EVAL_CLUSTER_MERGE_INSTRUCTION

    instruction = instruction_template.format(
        cluster_label=cluster_label,
        cluster_nodes_text=cluster_nodes_text,
        agent_abstractions_text=abstractions_text,
        cluster_scores_text=scores_text,
    )
    return [
        {"role": "system", "content": cfg.HOST_DECIDE_SYSTEM},
        {"role": "user", "content": instruction},
    ]


# ════════════════════════════════════════════════════════════════════════════
# 按簇批量评分工具
# ════════════════════════════════════════════════════════════════════════════

def build_cluster_scoring_tools(
    dimensions: list,
    node_ids: List[str],
) -> List[dict]:
    """构建簇批量评分工具：仅包含 submit_cluster_scores，不含 read_skill。

    submit_cluster_scores 接受一个 scores 数组，每个元素包含:
      node_id, dimension, score, comment
    """
    tools: List[dict] = []
    # 生成节点ID枚举说明
    node_id_desc = ", ".join(f'"{nid}"' for nid in node_ids)
    dim_keys = [d.key for d in dimensions]
    dim_desc = ", ".join(f'"{k}"' for k in dim_keys)
    tools.append({
        "type": "function",
        "function": {
            "name": "submit_cluster_scores",
            "description": (
                f"提交簇内所有节点的评分。每个节点的每个维度给出1-5分整数和一句评价。"
                f"节点ID可选: [{node_id_desc}]；维度key可选: [{dim_desc}]。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "scores": {
                        "type": "array",
                        "description": "评分记录数组",
                        "items": {
                            "type": "object",
                            "properties": {
                                "node_id": {"type": "string", "description": "节点ID"},
                                "dimension": {"type": "string", "description": "维度key"},
                                "score": {"type": "integer", "minimum": 1, "maximum": 5, "description": "评分(1-5)"},
                                "comment": {"type": "string", "description": "评价"},
                            },
                            "required": ["node_id", "dimension", "score", "comment"],
                        },
                    }
                },
                "required": ["scores"],
            },
        },
    })
    return tools


def make_cluster_scoring_tool_executor(
    agent_dir: str,
    score_collector: List[dict],
    node_ids: List[str],
    agent_id: str,
    agent_name: str,
    timestamp_fn: Callable[[], str],
    dimensions: list,
) -> Callable[[str, dict], str]:
    """返回簇批量评分工具执行器，仅支持 submit_cluster_scores。"""
    valid_node_ids = set(node_ids)
    valid_dim_keys = {d.key for d in dimensions}
    expected_count = len(node_ids) * len(valid_dim_keys)

    def executor(tool_name: str, tool_args: dict) -> str:
        if tool_name == "submit_cluster_scores":
            raw_scores = tool_args.get("scores", [])
            if not isinstance(raw_scores, list):
                return json.dumps(
                    {"status": "error", "message": "scores 必须是数组"},
                    ensure_ascii=False,
                )
            records = []
            errors = []
            for item in raw_scores:
                nid = item.get("node_id", "")
                dim = item.get("dimension", "")
                score = item.get("score")
                comment = item.get("comment", "")
                if nid not in valid_node_ids:
                    errors.append(f"无效节点ID: {nid}")
                    continue
                if dim not in valid_dim_keys:
                    errors.append(f"无效维度key: {dim}")
                    continue
                try:
                    score = int(score)
                    if not (1 <= score <= 5):
                        errors.append(f"分数超范围: {nid}/{dim}={score}")
                        continue
                except (ValueError, TypeError):
                    errors.append(f"分数非整数: {nid}/{dim}")
                    continue
                records.append({
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "node_id": nid,
                    "dimension": dim,
                    "score": score,
                    "comment": comment,
                    "timestamp": timestamp_fn(),
                })
            score_collector.extend(records)
            msg = f"已提交 {len(records)} 条评分记录"
            if errors:
                msg += f"，但有 {len(errors)} 条错误: {'; '.join(errors[:3])}"
            return json.dumps({"status": "ok", "message": msg}, ensure_ascii=False)
        return prompt_config.TOOL_ERROR_UNKNOWN.format(tool_name=tool_name)

    return executor
