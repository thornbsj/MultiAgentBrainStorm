import json
import logging
from typing import Callable, Dict, List

from config import AppConfig, prompt_config
from loaders.config_loader import load_skill_file

logger = logging.getLogger(__name__)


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
                        "label": {
                            "type": "string",
                            "description": "该观点的简短标题，不超过10字，用于在图谱中显示"
                        },
                        "description": {
                            "type": "string",
                            "description": "该观点的详细描述，不超过30字，补充说明观点的具体内容"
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
                    "required": ["label", "description", "source_agent", "quote"]
                }
            }
        }
    ]


def build_diverge_speak_tools(
    max_original: int = 2,
    max_derivative: int = 1,
    strategy: str = "diverge",
    baseline_mode: bool = False,
) -> List[dict]:
    """发散轮结构化输出工具定义：submit_viewpoints（Agent 提交结构化观点）。

    根据策略和配置动态生成 viewpoints 的 description，使 LLM 感知正确的数量要求。
    baseline 模式：总共最多 N 个，不区分类型。
    """
    # 构建 viewpoints description
    if baseline_mode:
        total = max(max_original, max_derivative)
        vp_desc = f"观点列表，总共最多{total}个观点，类型自选（original或derivative均可）。"
    else:
        vp_parts = []
        if strategy == "deep_cultivate":
            if max_derivative > 0:
                vp_parts.append(f"深耕轮提交最多{max_derivative}个衍生观点")
            if max_original > 0:
                vp_parts.append(f"最多{max_original}个原创观点")
        else:
            if max_original > 0:
                vp_parts.append(f"提交最多{max_original}个原创观点")
            if max_derivative > 0:
                vp_parts.append(f"最多{max_derivative}个衍生观点")
        vp_desc = "观点列表。" + "，".join(vp_parts) + "。" if vp_parts else "观点列表。"

    return [
        {
            "type": "function",
            "function": {
                "name": "submit_viewpoints",
                "description": "提交本轮的结构化观点。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "viewpoints": {
                            "type": "array",
                            "description": vp_desc,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": {"type": "string", "description": "观点标题，一句话吸引人的标题（10字左右）"},
                                    "description": {"type": "string", "description": "观点简述，用2-3句话解释这个点子具体是什么"},
                                    "source_type": {
                                        "type": "string",
                                        "enum": ["original", "derivative"],
                                        "description": "来源类型：original=完全原创，derivative=基于已有节点的衍生"
                                    },
                                    "parent_node_id": {
                                        "type": "string",
                                        "description": "（仅 derivative 需要）衍生来源的父节点 ID，从知识图谱中选择（如 node_xxxxxxxx）。original 类型无需填写，填写也会被忽略。"
                                    },
                                },
                                "required": ["label", "description", "source_type"],
                            },
                        }
                    },
                    "required": ["viewpoints"],
                },
            },
        }
    ]


def build_curation_tools() -> List[dict]:
    """主持人精选工具定义：submit_selections（从候选论点中精选指定数量的 ID）。"""
    return [
        {
            "type": "function",
            "function": {
                "name": "submit_selections",
                "description": "提交精选的论点 ID 列表，从候选中选出最有价值的论点。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "selected_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "精选的论点 ID 列表",
                        },
                    },
                    "required": ["selected_ids"],
                },
            },
        }
    ]


async def _dedup_same_round(viewpoints: List[dict], merger) -> List[dict]:
    """同轮观点语义去重（阶段 1.5，代码驱动）。

    使用 merger 的嵌入向量能力计算两两相似度，
    超过 AppConfig.PARENT_MATCH_THRESHOLD 的观点聚类合并，
    保留描述最长的观点作为代表，合并其他观点的 quote。
    """
    n = len(viewpoints)
    if n <= 1:
        return viewpoints

    texts = [v["description"] or v["label"] for v in viewpoints]
    try:
        emb_map = await merger._get_embeddings_batch(texts)
    except Exception as e:
        logger.warning(f"_dedup_same_round embedding failed: {e}")
        return viewpoints

    from services.conclusion_merger import _cosine_similarity

    sim_matrix = [[0.0] * n for _ in range(n)]
    for i in range(n):
        emb_i = emb_map.get(texts[i])
        if not emb_i:
            continue
        for j in range(i + 1, n):
            emb_j = emb_map.get(texts[j])
            if not emb_j:
                continue
            s = _cosine_similarity(emb_i, emb_j)
            sim_matrix[i][j] = s
            sim_matrix[j][i] = s

    assigned = [False] * n
    clusters: Dict[int, List[int]] = {}
    threshold = AppConfig.PARENT_MATCH_THRESHOLD

    for i in range(n):
        if assigned[i]:
            continue
        cluster = [i]
        assigned[i] = True
        for j in range(i + 1, n):
            if assigned[j]:
                continue
            if all(sim_matrix[j][k] >= threshold for k in cluster):
                cluster.append(j)
                assigned[j] = True
        clusters[i] = cluster

    deduped = []
    for members in clusters.values():
        rep = max(members, key=lambda i: len(viewpoints[i].get("description", "")))
        merged = dict(viewpoints[rep])
        extra_quotes = [
            viewpoints[i].get("quote", "") for i in members if i != rep
        ]
        if extra_quotes:
            merged["quote"] = merged.get("quote", "") + "\n" + "\n".join(extra_quotes)

        # 记录被合并的来源 Agent 及其观点标题
        merged_from = []
        for i in members:
            if i != rep:
                agent_name = viewpoints[i].get("source_agent", "")
                label = viewpoints[i].get("label", "")
                if agent_name and label:
                    merged_from.append({"agent": agent_name, "label": label})
        if merged_from:
            merged["merged_from_agents"] = merged_from

        deduped.append(merged)

    return deduped


async def _resolve_parent_id(parent_text: str, kg_service, merger) -> List[str]:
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

    # 直接节点 ID 匹配（如 node_xxxxxxxx）
    if parent_text.startswith("node_"):
        for node in nodes:
            if node.id == parent_text:
                return [parent_text]

    # 精确匹配（优先匹配 label，其次匹配 description）
    for node in nodes:
        if node.label.strip() == parent_text:
            return [node.id]
    for node in nodes:
        desc = (node.description or "").strip()
        if desc and desc == parent_text:
            return [node.id]

    # 包含匹配：parent_text 是某节点 label/description 的子串或反之
    for node in nodes:
        label = node.label.strip()
        desc = (node.description or "").strip()
        if label and (parent_text in label or label in parent_text):
            return [node.id]
        if desc and (parent_text in desc or desc in parent_text):
            return [node.id]

    # 向量相似度匹配（优先使用 description，若为空则回退到 label）
    try:
        from services.conclusion_merger import _cosine_similarity

        # 收集所有文本，一次性批量获取嵌入
        node_texts = []
        for node in nodes:
            nt = node.description or node.label
            if nt:
                node_texts.append(nt)
        all_texts = [parent_text] + node_texts
        emb_map = await merger._get_embeddings_batch(all_texts)

        parent_embedding = emb_map.get(parent_text)
        if parent_embedding:
            best_sim = 0.0
            best_id = None
            for node in nodes:
                node_text = node.description or node.label
                if not node_text:
                    continue
                node_embedding = emb_map.get(node_text)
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


def _truncate_content(label: str, description: str) -> tuple:
    """清理 label 和 description，不再做长度截断。"""
    return label.strip(), description.strip()


async def _check_duplicate_node(dedup_text: str, kg_service, merger):
    """语义去重检查，返回 (is_dup, similar_id)。"""
    existing_nodes = [{"id": n.id, "label": n.description or n.label} for n in kg_service.get_graph().nodes]
    return await merger.check_duplicate(dedup_text, existing_nodes)


async def _create_and_broadcast_node(
    kg_service, merger, ws_hub,
    label, description, parent_ids, source_agent,
    raw_quote, host_quote, dedup_text, turn_id,
):
    """创建新节点并广播 node_created 事件，返回 node_id。"""
    semantic_hash = await merger.compute_semantic_hash(dedup_text)
    node_id = await kg_service.add_node_from_tool(
        label=label,
        description=description,
        parent_ids=parent_ids,
        source_agent=source_agent,
        raw_quote=raw_quote,
        host_quote=host_quote,
        semantic_hash=semantic_hash,
        turn_id=turn_id,
    )
    await ws_hub.broadcast_node_created(
        node_id=node_id,
        label=label,
        parent_ids=parent_ids,
        created_by=source_agent or "host",
        description=description,
    )
    return node_id


def make_add_node_executor(kg_service, merger, ws_hub, turn_id: str = "", current_speeches: List[dict] = None):
    """创建 add_node 工具的执行器
    
    Args:
        kg_service: 知识图谱服务
        merger: 结论合并服务（同时提供嵌入向量能力）
        ws_hub: WebSocket广播管理器
        turn_id: 当前轮次标识，用于追踪节点来源轮次
        current_speeches: 当前轮次的发言列表，用于自动查找Agent原话
    """
    _speeches = current_speeches or []

    def _find_agent_speech(agent_name: str) -> str:
        """根据Agent名称查找当轮发言内容"""
        for s in _speeches:
            if s.get("agent_name", "") == agent_name or s.get("agent_id", "") == agent_name:
                return s.get("content", "")
        return ""

    async def execute_add_node(arguments: dict) -> str:
        label = arguments.get("label", "")
        description = arguments.get("description", "")
        parent_text = arguments.get("parent", "")
        source_agent = arguments.get("source_agent", "")
        host_quote = arguments.get("quote", "")  # 主持人截取的相关原话

        # 自动查找该Agent当轮的发言作为完整原话引用
        raw_quote = _find_agent_speech(source_agent)

        # 1. 截断超长内容
        label, description = _truncate_content(label, description)

        # 2. 解析父节点
        parent_ids = await _resolve_parent_id(parent_text, kg_service, merger)

        # 3. 语义去重检查（使用 description 进行语义匹配，若 description 为空则使用 label）
        dedup_text = description or label
        is_dup, similar_id = await _check_duplicate_node(dedup_text, kg_service, merger)

        if is_dup and similar_id:
            return json.dumps({"node_id": similar_id, "action": "merged", "message": f"观点与已有节点相似，已合并到 {similar_id}"}, ensure_ascii=False)

        # 4. 创建新节点并广播
        node_id = await _create_and_broadcast_node(
            kg_service, merger, ws_hub,
            label=label, description=description, parent_ids=parent_ids,
            source_agent=source_agent, raw_quote=raw_quote,
            host_quote=host_quote, dedup_text=dedup_text, turn_id=turn_id,
        )

        return json.dumps({"node_id": node_id, "action": "created", "message": f"已创建新节点: {label}"}, ensure_ascii=False)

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


