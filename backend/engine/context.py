import json
from typing import Any, Callable, Dict, List

from config import prompt_config
from loaders.config_loader import load_skill_file
from models.agent import AgentState
from models.session import EvalDimension


def build_dimension_descriptions(dimensions: list[EvalDimension], for_scoring: bool = True) -> str:
    """根据维度列表生成 prompt 中的维度说明文本"""
    lines = []
    for i, d in enumerate(dimensions, 1):
        if for_scoring:
            lines.append(f"- {d.label}({d.key})：{d.description}")
        else:
            lines.append(f"{i}. {d.label}({d.key})：{d.description}")
    return "\n".join(lines)


def build_tools() -> List[dict]:
    """构建可用 Function Tools 定义列表（OpenAI tools 格式）。"""
    return [
        {
            "type": "function",
            "function": {
                "name": "read_skill",
                "description": prompt_config.TOOL_READ_SKILL_DESCRIPTION,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {
                            "type": "string",
                            "description": prompt_config.TOOL_READ_SKILL_FILENAME_DESC,
                        }
                    },
                    "required": ["filename"],
                },
            },
        }
    ]


def build_host_tools() -> List[dict]:
    """构建主持人专用 Function Tools 定义列表（仅包含 add_node）。"""
    # ── 未来扩展计划 (v2.2) ─────────────────────────────
    # 以下工具函数将在后续版本中实现：
    # - merge_nodes: 合并语义相近的节点
    # - suggest_revision: 建议修订已有节点内容
    # - query_graph: 查询图谱结构和统计信息
    # ─────────────────────────────────────────────────
    return [
        {
            "type": "function",
            "function": {
                "name": "add_node",
                "description": "向知识图谱添加一个提炼后的观点节点。主持人在发散轮分析Agent发言后调用此工具提炼核心观点。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": {
                            "type": "string",
                            "description": "提炼的观点，不超过30字"
                        },
                        "parent": {
                            "type": "string",
                            "description": "父节点的自然语言描述文本。如果该观点是对某已有观点的补充或延伸，填写该已有观点的文本；如果是全新独立观点，留空即可"
                        },
                        "source_agent": {
                            "type": "string",
                            "description": "原始提出该观点的Agent名称"
                        },
                        "quote": {
                            "type": "string",
                            "description": "截取Agent发言中与该观点直接相关的原话片段（不是全部发言，而是最相关的那几句）"
                        }
                    },
                    "required": ["content", "source_agent", "quote"]
                }
            }
        }
    ]


def make_add_node_executor(kg_service, merger, ws_hub, turn_id: str = "", current_speeches: List[dict] = None):
    """创建 add_node 工具的执行器
    
    Args:
        kg_service: 知识图谱服务
        merger: 结论合并服务（同时提供嵌入向量能力）
        ws_hub: WebSocket广播管理器
        turn_id: 当前轮次标识，用于追踪节点来源轮次
        current_speeches: 当前轮次的发言列表，用于自动查找Agent原话
    """
    from config import AppConfig
    _speeches = current_speeches or []

    def _find_agent_speech(agent_name: str) -> str:
        """根据Agent名称查找当轮发言内容"""
        for s in _speeches:
            if s.get("agent_name", "") == agent_name or s.get("agent_id", "") == agent_name:
                return s.get("content", "")
        return ""

    async def _resolve_parent(parent_text: str) -> List[str]:
        """将自然语言父节点文本解析为节点ID列表。
        
        策略：
        1. 空文本 → 默认挂到 topic_root
        2. 精确/包含文本匹配节点 label
        3. 向量相似度匹配（阈值从 AppConfig.PARENT_MATCH_THRESHOLD 读取）
        4. 均未匹配 → 默认 topic_root
        """
        if not parent_text or not parent_text.strip():
            return ["topic_root"]

        parent_text = parent_text.strip()
        nodes = kg_service.get_graph().nodes

        # 精确匹配（忽略首尾空格）
        for node in nodes:
            if node.label.strip() == parent_text:
                return [node.id]

        # 包含匹配：parent_text 是某节点 label 的子串或反之
        for node in nodes:
            label = node.label.strip()
            if label and (parent_text in label or label in parent_text):
                return [node.id]

        # 向量相似度匹配
        try:
            from services.conclusion_merger import _cosine_similarity

            parent_embedding = await merger._get_embedding(parent_text)
            if parent_embedding:
                best_sim = 0.0
                best_id = None
                for node in nodes:
                    if not node.label:
                        continue
                    node_embedding = await merger._get_embedding(node.label)
                    if not node_embedding:
                        continue
                    sim = _cosine_similarity(parent_embedding, node_embedding)
                    if sim > best_sim:
                        best_sim = sim
                        best_id = node.id
                if best_sim >= AppConfig.PARENT_MATCH_THRESHOLD and best_id:
                    return [best_id]
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"_resolve_parent vector match failed: {e}")

        # 均未匹配到，默认挂到 topic_root
        return ["topic_root"]

    async def execute_add_node(arguments: dict) -> str:
        content = arguments.get("content", "")
        parent_text = arguments.get("parent", "")
        source_agent = arguments.get("source_agent", "")
        host_quote = arguments.get("quote", "")  # 主持人截取的相关原话

        # 自动查找该Agent当轮的发言作为完整原话引用
        raw_quote = _find_agent_speech(source_agent)

        # 1. 截断超长内容
        if len(content) > 30:
            content = content[:30]

        # 2. 解析父节点
        parent_ids = await _resolve_parent(parent_text)

        # 3. 语义去重检查
        existing_nodes = [{"id": n.id, "label": n.label} for n in kg_service.get_graph().nodes]
        is_dup, similar_id = await merger.check_duplicate(content, existing_nodes)

        if is_dup and similar_id:
            return json.dumps({"node_id": similar_id, "action": "merged", "message": f"观点与已有节点相似，已合并到 {similar_id}"}, ensure_ascii=False)

        # 4. 计算语义哈希
        semantic_hash = await merger.compute_semantic_hash(content)

        # 5. 创建新节点
        node_id = await kg_service.add_node_from_tool(
            content=content,
            parent_ids=parent_ids,
            source_agent=source_agent,
            raw_quote=raw_quote,
            host_quote=host_quote,
            semantic_hash=semantic_hash,
            turn_id=turn_id,
        )

        # 6. 广播 node_created 事件
        await ws_hub.broadcast_node_created(
            node_id=node_id,
            label=content,
            parent_ids=parent_ids,
            created_by=source_agent or "host",
            description=content
        )

        return json.dumps({"node_id": node_id, "action": "created", "message": f"已创建新节点: {content}"}, ensure_ascii=False)

    return execute_add_node


def make_skill_tool_executor(agent_dir: str) -> Callable[[str, dict], str]:
    """返回一个 tool_executor，支持读取 agent_dir/skills/ 下的 markdown 文件。"""

    def executor(tool_name: str, tool_args: dict) -> str:
        if tool_name == "read_skill":
            filename = tool_args.get("filename", "")
            if not filename:
                return prompt_config.TOOL_ERROR_MISSING_PARAM
            content = load_skill_file(agent_dir, filename)
            if not content:
                return prompt_config.TOOL_ERROR_FILE_NOT_FOUND.format(filename=filename)
            return content
        return prompt_config.TOOL_ERROR_UNKNOWN.format(tool_name=tool_name)

    return executor


def build_scoring_tools(dimensions: list[EvalDimension]) -> List[dict]:
    """构建评分阶段可用 Function Tools 定义列表（read_skill + submit_score）。"""
    tools = build_tools()
    properties = {}
    required = []
    for d in dimensions:
        properties[f"{d.key}_score"] = {
            "type": "integer", "minimum": 1, "maximum": 5,
            "description": f"{d.label}评分(1-5)"
        }
        properties[f"{d.key}_comment"] = {
            "type": "string",
            "description": f"{d.label}评价"
        }
        required.extend([f"{d.key}_score", f"{d.key}_comment"])

    tools.append({
        "type": "function",
        "function": {
            "name": "submit_score",
            "description": f"提交{len(dimensions)}个维度的独立评分。每个维度1-5分整数，附一句评价。",
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    })
    return tools


def build_dedup_vote_tools() -> List[dict]:
    """构建去重投票阶段可用 Function Tools 定义列表（read_skill + vote_dedup）。"""
    tools = build_tools()
    tools.append({
        "type": "function",
        "function": {
            "name": "vote_dedup",
            "description": "对当前论点是否与已讨论节点重复进行投票。",
            "parameters": {
                "type": "object",
                "properties": {
                    "vote": {
                        "type": "string",
                        "enum": ["duplicate", "not_duplicate"],
                        "description": "duplicate=重复, not_duplicate=不重复"
                    },
                    "reason": {
                        "type": "string",
                        "description": "投票理由"
                    }
                },
                "required": ["vote", "reason"],
            },
        },
    })
    return tools


def make_scoring_tool_executor(
    agent_dir: str,
    score_collector: List[dict],
    node_id: str,
    agent_id: str,
    agent_name: str,
    timestamp_fn: Callable[[], str],
    dimensions: list[EvalDimension],
) -> Callable[[str, dict], str]:
    """返回一个 tool_executor，支持 read_skill 和 submit_score。

    Args:
        agent_dir: Agent的技能目录
        score_collector: 共享的可变列表，用于收集评分记录
        node_id: 当前评估的节点ID
        agent_id: 当前Agent的ID
        agent_name: 当前Agent的名称
        timestamp_fn: 获取当前时间戳的函数
        dimensions: 评价维度列表
    """
    dim_keys = [d.key for d in dimensions]
    dim_count = len(dim_keys)

    def executor(tool_name: str, tool_args: dict) -> str:
        if tool_name == "read_skill":
            filename = tool_args.get("filename", "")
            if not filename:
                return prompt_config.TOOL_ERROR_MISSING_PARAM
            content = load_skill_file(agent_dir, filename)
            if not content:
                return prompt_config.TOOL_ERROR_FILE_NOT_FOUND.format(filename=filename)
            return content
        elif tool_name == "submit_score":
            records = []
            for dim_key in dim_keys:
                score_key = f"{dim_key}_score"
                comment_key = f"{dim_key}_comment"
                score = tool_args.get(score_key)
                comment = tool_args.get(comment_key, "")
                if score is not None:
                    try:
                        score = int(score)
                        if 1 <= score <= 5:
                            records.append({
                                "agent_id": agent_id,
                                "agent_name": agent_name,
                                "node_id": node_id,
                                "dimension": dim_key,
                                "score": score,
                                "comment": comment,
                                "timestamp": timestamp_fn(),
                            })
                    except (ValueError, TypeError):
                        pass

            if len(records) == dim_count:
                score_collector.extend(records)
                return json.dumps(
                    {"status": "ok", "message": f"{dim_count}个维度评分已提交"},
                    ensure_ascii=False,
                )
            return json.dumps(
                {"status": "error", "message": f"需要提交{dim_count}个维度的评分，当前仅收到{len(records)}个"},
                ensure_ascii=False,
            )
        return prompt_config.TOOL_ERROR_UNKNOWN.format(tool_name=tool_name)

    return executor


def make_dedup_vote_tool_executor(
    agent_dir: str,
    vote_collector: List[dict],
    node_id: str,
    agent_id: str,
    agent_name: str,
    timestamp_fn: Callable[[], str],
) -> Callable[[str, dict], str]:
    """返回一个 tool_executor，支持 read_skill 和 vote_dedup。

    Args:
        agent_dir: Agent的技能目录
        vote_collector: 共享的可变列表，用于收集投票记录
        node_id: 当前评估的节点ID
        agent_id: 当前Agent的ID
        agent_name: 当前Agent的名称
        timestamp_fn: 获取当前时间戳的函数
    """

    def executor(tool_name: str, tool_args: dict) -> str:
        if tool_name == "read_skill":
            filename = tool_args.get("filename", "")
            if not filename:
                return prompt_config.TOOL_ERROR_MISSING_PARAM
            content = load_skill_file(agent_dir, filename)
            if not content:
                return prompt_config.TOOL_ERROR_FILE_NOT_FOUND.format(filename=filename)
            return content
        elif tool_name == "vote_dedup":
            vote_val = tool_args.get("vote", "")
            reason = tool_args.get("reason", "")
            if vote_val in ("duplicate", "not_duplicate"):
                vote_record = {
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "node_id": node_id,
                    "vote": vote_val,
                    "reason": reason,
                    "timestamp": timestamp_fn(),
                }
                vote_collector.append(vote_record)
                return json.dumps(
                    {"status": "ok", "message": f"去重投票已记录: {vote_val}"},
                    ensure_ascii=False,
                )
            return json.dumps(
                {"status": "error", "message": "无效的投票值，请使用 duplicate 或 not_duplicate"},
                ensure_ascii=False,
            )
        return prompt_config.TOOL_ERROR_UNKNOWN.format(tool_name=tool_name)

    return executor

# ════════════════════════════════════════════════════════════════════════════
# 三阶段流程新增上下文构建函数
# ════════════════════════════════════════════════════════════════════════════

def build_verdict_vote_context(
    topic_label: str,
    host_summary: str,
    agent_state: AgentState,
    cfg,
) -> List[Dict[str, str]]:
    """构建裁决投票上下文"""
    instruction = cfg.verdict_vote_instruction.format(
        topic_label=topic_label,
        host_summary=host_summary,
    )
    system_prompt = prompt_config.PERSONA_TEMPLATE.format(
        name=agent_state.name, personality=agent_state.personality
    )
    return [
        {"role": "user", "content": instruction},
        {"role": "system", "content": system_prompt},
    ]


def build_host_summarize_context(
    topic_label: str,
    discussion_summary: str,
    cfg,
) -> List[Dict[str, str]]:
    """构建主持人总结上下文"""
    instruction = cfg.host_summarize_instruction.format(
        topic_label=topic_label,
        discussion_summary=discussion_summary,
    )
    return [
        {"role": "user", "content": instruction},
        {"role": "system", "content": cfg.HOST_SUMMARIZE_SYSTEM}
    ]


def build_diverge_speak_context(
    topic: str,
    topic_description: str,
    core_topics_summary: str,
    recent_speeches_xml: str,
    agent_state: AgentState,
    cfg,
) -> List[Dict[str, str]]:
    """构建发散轮发言上下文"""
    system_lines = _build_diverge_system_parts(
        topic_description, agent_state
    )
    return [
        {"role": "user", "content": _build_diverge_instruction(topic, core_topics_summary, recent_speeches_xml)},
        {"role": "system", "content": "\n".join(system_lines)},
    ]


def _build_diverge_system_parts(
    topic_description: str,
    agent_state: AgentState,
) -> List[str]:
    """构建发散轮系统提示词各部分（包含 skills），供 tool call 第一轮使用"""
    system_lines = [
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent_state.name, personality=agent_state.personality
        ),
    ]
    if agent_state.skills_manifest:
        system_lines.append(prompt_config.SKILLS_MANIFEST_HEADER.format(manifest=agent_state.skills_manifest))
        system_lines.append(prompt_config.SKILLS_TOOL_INSTRUCTION)
    if topic_description:
        system_lines.append(f"【主题描述】{topic_description}")
    system_lines.append(prompt_config.DIVERGE_RULES)
    return system_lines


def build_diverge_system_prompt_for_tool_after(
    topic_description: str,
    agent_state: AgentState,
) -> str:
    """构建工具调用后的轻量级系统提示词（不含 skills 部分）"""
    system_lines = [
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent_state.name, personality=agent_state.personality
        ),
    ]
    if topic_description:
        system_lines.append(f"【主题描述】{topic_description}")
    system_lines.append(prompt_config.DIVERGE_RULES)
    return "\n".join(system_lines)


def _build_diverge_instruction(
    topic: str,
    core_topics_summary: str,
    recent_speeches_xml: str,
) -> str:
    """构建发散轮 user 指令"""
    return prompt_config.diverge_speak_instruction.format(
        topic=topic,
        core_topics_summary=core_topics_summary,
        recent_speeches_xml=recent_speeches_xml,
    )


def build_eval_dedup_host_context(
    node_label: str,
    host_quotes_text: str,
    discussed_nodes: List[Dict[str, Any]],
    cfg,
) -> List[Dict[str, str]]:
    """构建主持人去重检查上下文"""
    nodes_text = "\n".join(
        f"- [{n.get('node_id', '')}] {n.get('label', '')}: {n.get('description', '')}"
        for n in discussed_nodes
    ) if discussed_nodes else "（空）"

    instruction = cfg.EVAL_DEDUP_HOST_INSTRUCTION.format(
        node_label=node_label,
        host_quotes_text=host_quotes_text,
        discussed_nodes=nodes_text,
    )
    return [
        {"role": "system", "content": cfg.HOST_DECIDE_SYSTEM},
        {"role": "user", "content": instruction},
    ]


def build_eval_dedup_vote_context(
    node_label: str,
    host_quotes_text: str,
    host_duplicate_node_label: str,
    host_reason: str,
    agent_state: AgentState,
    cfg,
) -> List[Dict[str, str]]:
    """构建Agent去重投票上下文"""
    instruction = cfg.EVAL_DEDUP_VOTE_INSTRUCTION.format(
        node_label=node_label,
        host_quotes_text=host_quotes_text,
        host_duplicate_node_label=host_duplicate_node_label,
        host_reason=host_reason,
    )
    system_lines = [
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent_state.name, personality=agent_state.personality
        ),
    ]
    if agent_state.skills_manifest:
        system_lines.append(prompt_config.SKILLS_MANIFEST_HEADER.format(manifest=agent_state.skills_manifest))
        system_lines.append(prompt_config.CONVERGENCE_TOOL_INSTRUCTION)

    return [
        {"role": "system", "content": "\n".join(system_lines)},
        {"role": "user", "content": instruction},
    ]


def build_eval_structured_discuss_context(
    node_label: str,
    host_quotes_text: str,
    other_speeches: str,
    agent_state: AgentState,
    cfg,
    dimensions: list[EvalDimension],
    conv_guidance: str = "",
) -> List[Dict[str, str]]:
    """构建结构化讨论上下文"""
    # 如果有指导语，添加前缀
    conv_guidance_text = ""
    if conv_guidance and conv_guidance.strip():
        conv_guidance_text = f"【大方向指导】\n{conv_guidance.strip()}\n\n"
    
    dim_desc = build_dimension_descriptions(dimensions, for_scoring=False)
    instruction = cfg.EVAL_STRUCTURED_DISCUSS_INSTRUCTION.format(
        node_label=node_label,
        host_quotes_text=host_quotes_text,
        other_speeches=other_speeches,
        conv_guidance=conv_guidance_text,
        dimension_descriptions=dim_desc,
    )
    system_lines = [
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent_state.name, personality=agent_state.personality
        ),
    ]
    if agent_state.skills_manifest:
        system_lines.append(prompt_config.SKILLS_MANIFEST_HEADER.format(manifest=agent_state.skills_manifest))
        system_lines.append(prompt_config.SKILLS_TOOL_INSTRUCTION)
    system_lines.append(prompt_config.ANTI_CONFORMITY_HINT)

    return [
        {"role": "system", "content": "\n".join(system_lines)},
        {"role": "user", "content": instruction},
    ]


def build_eval_scoring_context(
    node_label: str,
    host_quotes_text: str,
    discussion_speeches: str,
    agent_state: AgentState,
    cfg,
    dimensions: list[EvalDimension],
    conv_guidance: str = "",
) -> List[Dict[str, str]]:
    """构建独立评分上下文"""
    # 如果有指导语，添加前缀
    conv_guidance_text = ""
    if conv_guidance and conv_guidance.strip():
        conv_guidance_text = f"【大方向指导】\n{conv_guidance.strip()}\n\n"
    
    dim_desc = build_dimension_descriptions(dimensions, for_scoring=True)
    instruction = cfg.EVAL_SCORING_INSTRUCTION.format(
        node_label=node_label,
        host_quotes_text=host_quotes_text,
        discussion_speeches=discussion_speeches,
        conv_guidance=conv_guidance_text,
        dimension_descriptions=dim_desc,
    )
    system_lines = [
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent_state.name, personality=agent_state.personality
        ),
    ]
    if agent_state.skills_manifest:
        system_lines.append(prompt_config.SKILLS_MANIFEST_HEADER.format(manifest=agent_state.skills_manifest))
        system_lines.append(prompt_config.CONVERGENCE_TOOL_INSTRUCTION)

    return [
        {"role": "system", "content": "\n".join(system_lines)},
        {"role": "user", "content": instruction},
    ]


def build_eval_abstract_context(
    node_label: str,
    host_quotes_text: str,
    discussion_speeches: str,
    agent_state: AgentState,
    cfg,
    conv_guidance: str = "",
) -> List[Dict[str, str]]:
    """构建Agent可复用性提炼上下文"""
    # 如果有指导语，添加前缀
    conv_guidance_text = ""
    if conv_guidance and conv_guidance.strip():
        conv_guidance_text = f"【大方向指导】\n{conv_guidance.strip()}\n\n"
    
    instruction = cfg.EVAL_ABSTRACT_INSTRUCTION.format(
        node_label=node_label,
        host_quotes_text=host_quotes_text,
        discussion_speeches=discussion_speeches,
        conv_guidance=conv_guidance_text,
    )
    system_lines = [
        prompt_config.PERSONA_TEMPLATE.format(
            name=agent_state.name, personality=agent_state.personality
        ),
    ]
    if agent_state.skills_manifest:
        system_lines.append(prompt_config.SKILLS_MANIFEST_HEADER.format(manifest=agent_state.skills_manifest))

    return [
        {"role": "system", "content": "\n".join(system_lines)},
        {"role": "user", "content": instruction},
    ]


def build_eval_host_merge_context(
    node_label: str,
    host_quotes_text: str,
    agent_abstractions: List[Dict[str, Any]],
    cfg,
) -> List[Dict[str, str]]:
    """构建主持人收敛合并上下文"""
    abstractions_text = "\n".join(
        f"- {a.get('agent_name', '')}: {a.get('abstraction', '')}"
        for a in agent_abstractions
    ) if agent_abstractions else "（无）"

    instruction = cfg.EVAL_HOST_MERGE_ABSTRACTION_INSTRUCTION.format(
        node_label=node_label,
        host_quotes_text=host_quotes_text,
        agent_abstractions=abstractions_text,
    )
    return [
        {"role": "system", "content": cfg.HOST_DECIDE_SYSTEM},
        {"role": "user", "content": instruction},
    ]
