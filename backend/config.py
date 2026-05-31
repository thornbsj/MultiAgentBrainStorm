import os
from dotenv import load_dotenv

load_dotenv(override=True)


class AppConfig:
    """应用全局配置，从环境变量读取敏感信息"""

    # LLM配置（DashScope）
    DASHSCOPE_API_KEY: str = os.getenv("DASHSCOPE_API_KEY", "")
    DASHSCOPE_MODEL: str = os.getenv("DASHSCOPE_MODEL", "qwen-plus")
    DASHSCOPE_EMBEDDING_MODEL: str = os.getenv("DASHSCOPE_EMBEDDING_MODEL", "text-embedding-v2")
    LLM_TIMEOUT: int = int(os.getenv("LLM_TIMEOUT", "60"))

    # 父节点向量匹配阈值（当文本匹配失败时，使用向量相似度匹配父节点的最低阈值）
    PARENT_MATCH_THRESHOLD: float = float(os.getenv("PARENT_MATCH_THRESHOLD", "0.7"))

    # 发散轮历史发言窗口（给Agent展示最近N轮的发言记录）
    DIVERGE_SPEECH_HISTORY_WINDOW: int = int(os.getenv("DIVERGE_SPEECH_HISTORY_WINDOW", "3"))

    # 路径配置
    PROJECT_ROOT: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    # Agent配置目录（发散轮和标准轮分开）
    AGENTS_DIV_DIR: str = os.path.join(PROJECT_ROOT, "config", "agents_div")
    AGENTS_CONV_DIR: str = os.path.join(PROJECT_ROOT, "config", "agents_conv")
    DATA_DIR: str = os.path.join(PROJECT_ROOT, "data")
    LOGS_DIR: str = os.path.join(PROJECT_ROOT, "data", "logs")
    AVATARS_DIR: str = os.path.join(PROJECT_ROOT, "data", "avatars")

    # 图谱备份目录
    GRAPH_BACKUPS_DIR: str = os.path.join(PROJECT_ROOT, "data", "graph_backups")
    
    # 会话快照目录（用于调试模式下的保存/恢复）
    SESSION_SNAPSHOTS_DIR: str = os.path.join(PROJECT_ROOT, "data", "session_snapshots")

    # 节点评估配置
    EVAL_FEASIBILITY_THRESHOLD: float = float(os.getenv("EVAL_FEASIBILITY_THRESHOLD", "0.5"))
    EVAL_STRATEGY: str = os.getenv("EVAL_STRATEGY", "top_down")  # "top_down" | "bottom_up"
    MAX_EVAL_ROUNDS_PER_NODE: int = int(os.getenv("MAX_EVAL_ROUNDS_PER_NODE", "5"))

    # 新标准轮评估阈值配置
    EVAL_DEDUP_VOTE_THRESHOLD: float = float(os.getenv("EVAL_DEDUP_VOTE_THRESHOLD", "0.5"))  # 去重投票阈值
    EVAL_T_NOVELTY: float = float(os.getenv("EVAL_T_NOVELTY", "3"))       # 新颖性最低要求
    EVAL_T_IMPACT: float = float(os.getenv("EVAL_T_IMPACT", "2"))         # 影响力最低要求
    EVAL_T_FEASIBILITY: float = float(os.getenv("EVAL_T_FEASIBILITY", "2"))  # 可行性最低要求
    EVAL_T_REUSE: float = float(os.getenv("EVAL_T_REUSE", "2"))           # 可复用性最低要求
    EVAL_T_OVERALL: float = float(os.getenv("EVAL_T_OVERALL", "3.0"))     # 总平均分最低要求

    # Function Calling 工具调用最大连续失败次数
    MAX_TOOL_CALL_RETRIES: int = int(os.getenv("MAX_TOOL_CALL_RETRIES", "3"))

    # 持久化文件路径
    KNOWLEDGE_GRAPH_PATH: str = os.path.join(PROJECT_ROOT, "data", "knowledge_graph.json")
    AGENTS_STATE_PATH: str = os.path.join(PROJECT_ROOT, "data", "agents_state.json")
    SESSION_META_PATH: str = os.path.join(PROJECT_ROOT, "data", "session_meta.json")
    ACTION_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "action_log.jsonl")
    REJECTED_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "rejected_ideas_log.jsonl")
    LLM_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "llm_calls.jsonl")
    TOOL_CALLS_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "tool_calls.jsonl")

    @classmethod
    def ensure_dirs(cls) -> None:
        """确保所有必要目录存在"""
        for d in [cls.DATA_DIR, cls.LOGS_DIR, cls.AVATARS_DIR,
                  cls.AGENTS_DIV_DIR, cls.AGENTS_CONV_DIR, cls.GRAPH_BACKUPS_DIR,
                  cls.SESSION_SNAPSHOTS_DIR]:
            os.makedirs(d, exist_ok=True)


class PromptConfig:
    """LLM 提示词模板配置，所有与 LLM 交互的提示词集中于此，方便迭代优化。"""

    # ── System Prompt ──
    PERSONA_TEMPLATE: str = "你是{name}，{personality}"
    SKILLS_MANIFEST_HEADER: str = "\n你的可用技能清单（目录）：\n{manifest}"
    SKILLS_TOOL_INSTRUCTION: str = (
        "\n你**必须**调用`read_skill`工具读取上述清单中的技能文件，"
        "获取更专业的思考框架来辅助你的回答。"
        "你可以一次性读取多个相关技能。"
    )
    ANTI_CONFORMITY_HINT: str = (
        "\n【重要】你可以完全忽略之前的讨论，除非你认为有必要引用。"
        "保持你独特的视角，不要无条件趋同于其他人的观点。"
    )
    DIVERGE_RULES: str = (
        "\n【发散轮规则】请结合你自己的人设，从你自身领域的角度看待问题，"
        "输出自由、发散的想法碎片。"
        "不要提出正式结论、投票或引用已有图谱。"
        "想法可以荒谬、不连贯，鼓励创意爆发。\n"
        "【输出格式】\n"
        "请一次丢出3张【创意卡牌】，每张卡牌上写了一个独立的点子。\n"
        "卡牌1：[吸引人的标题]\n"
        "——用一两句话描述，可以蹦出一点个人联想。\n"

        "卡牌2：[另一个标题]\n"
        "——用一两句话描述。\n"

        "卡牌3：[第三个标题]\n"
        "——用一两句话描述。"
    )
    CONVERGENCE_TOOL_INSTRUCTION: str = (
        "\n你可以调用 `read_skill` 工具读取上述技能文件获取专业分析框架。"
        "当你对当前论点形成明确判断后，请调用 `vote` 工具投出可行性票。"
    )

    # ── User Prompt 前缀 ──
    TOPIC_PREFIX: str = "头脑风暴主题：{topic}"
    WORKING_MEMORY_HEADER: str = "[工作记忆 - 最近发言]"
    PERSONAL_CACHE_HEADER: str = "[你之前提出的狂野想法（可以继续发展）]"

    # ── Function Tool 定义 ──
    TOOL_READ_SKILL_DESCRIPTION: str = (
        "读取指定技能文件的完整内容。当你觉得某个技能文件的内容"
        "可能帮助你更好地回答当前话题时调用此工具。你可以并行调用多个技能。"
    )
    TOOL_READ_SKILL_FILENAME_DESC: str = "要读取的技能文件名，例如 'domain_overview.md'"

    # ── Tool 执行错误信息模板 ──
    TOOL_ERROR_FILE_NOT_FOUND: str = "[Error] 技能文件 '{filename}' 不存在或为空。"
    TOOL_ERROR_UNKNOWN: str = "[Error] 未知工具: {tool_name}"
    TOOL_ERROR_MISSING_PARAM: str = "[Error] 缺少必需参数: {param_name}"
    TOOL_ERROR_FAILED: str = (
        "[Tool Error] 调用 {tool_name} 失败（已重试{max_retries}次）：{last_error}"
    )

    # ── 知识图谱摘要格式（供 LLM 阅读）──
    GRAPH_EMPTY: str = "（空）"
    GRAPH_SUMMARY_TOPIC_PREFIX: str = "主题：{label}"
    GRAPH_SUMMARY_CONCLUSION_PREFIX: str = "  结论：{label}"
    GRAPH_SUMMARY_VOTES_SUFFIX: str = "（{votes}票）"
    GRAPH_SUMMARY_CONCLUSIONS_COUNT: str = "已有 {count} 个采纳结论："

    # ── 知识图谱节点 description ──
    GRAPH_NODE_TOPIC_DESCRIPTION: str = "头脑风暴主题：{topic}"

    # ── Mock 默认回复 ──
    MOCK_DEFAULT_RESPONSE: str = "这是一个测试回复。"

    # ── AI主持人决策指令 ──
    HOST_DECIDE_SYSTEM: str = "你是一场头脑风暴讨论的AI主持人。你的角色是控制讨论进度。"

    # ── AI主持人总结指令 ──
    # 主持人总结阶段的 system prompt
    HOST_SUMMARIZE_SYSTEM: str = "你是头脑风暴的AI主持人，负责总结讨论要点。"

    # 标准轮结束后供主持人总结使用的讨论摘要模板
    HOST_DISCUSSION_SUMMARY_TEMPLATE: str = "论点 '{topic_label}' 的讨论内容（已完成标准轮讨论）"

    host_summarize_instruction: str = (
        "你是头脑风暴的AI主持人。所有论点的讨论已经结束，请为以下论点生成总结。\n\n"
        "论点：{topic_label}\n"
        "讨论记录摘要：\n{discussion_summary}\n\n"
        "请严格按以下JSON格式输出：\n"
        '"key_points": ["关键观点1", "关键观点2"], "controversies": ["争议点1"], "initial_status": "active或pruned"'
    )

    # ── 裁决投票指令 ──
    verdict_vote_instruction: str = (
        "头脑风暴讨论已结束，现在进入综合裁决投票环节。\n\n"
        "请对以下论点进行投票：\n"
        "论点：{topic_label}\n"
        "主持人总结：{host_summary}\n\n"
        "你的投票选项（三选一）：\n"
        "- adopt：采纳（你认为这个观点有价值，应该保留）\n"
        "- pending：待定（你持中立态度，需要更多信息）\n"
        "- reject：拒绝（你认为这个观点不可行或不重要）\n\n"
        "请严格按以下JSON格式输出：\n"
        '"vote": "adopt或pending或reject", "reason": "投票理由"'
    )

    # ── AI主持人提取观点指令 ──
    # 赦免权说明块：当发散轮存在 jump_thinking=True 的 Agent 时，
    # 会将该块填入 host_extract_instruction 的 {jump_thinking_block} 占位符。
    # 占位符 {amnesty_agents} 为逗号分隔的拥有赦免权的 Agent 名称/ID。
    JUMP_THINKING_AMNESTY_BLOCK: str = (
        "\n【赦免权角色】\n"
        "以下角色拥有「赦免权」：{amnesty_agents}\n"
        "他们的想法往往天真、跳跃、甚至看似荒谬，但可能蕴含突破性的启发。\n"
        "对于拥有赦免权的 Agent，请放宽「新观点」判定标准：\n"
        "- 即使想法显得不成熟或跨界，也应优先通过 add_node 收录入图谱；\n"
        "- 仅在确属简单附和或与已有节点相似时才不记录；\n"
        "- 若与某个已有节点存在弱关联，优先设为其子节点。\n"
    )

    # 发散轮主持人提取观点阶段的 user prompt 模板
    HOST_EXTRACT_USER_TEMPLATE: str = (
        "以下是本轮Agent的发言：\n\n{formatted_speeches}\n\n"
        "请分析上述发言，提炼出各个核心观点，"
        "使用add_node工具逐个添加到知识图谱。\n"
        "每个观点不超过30字，需指明来源Agent(source_agent)和关联的父节点(parent)。\n"
        "parent请填写已有节点的自然语言文本（而非ID），如果是全新独立观点则留空。\n"
        "quote请填写Agent发言中与该观点直接相关的原话片段（截取最相关的几句，不需要全部发言）。"
    )

    # ── AI主持人提取观点指令 ──
    host_extract_instruction: str = (
        "你是一场头脑风暴讨论的AI主持人，负责从Agent发言中提取有价值的新观点并记录到知识图谱中。\n\n"
        "当前讨论主题：{topic}\n"
        "主题描述：{topic_description}\n"
        "已有图谱节点：\n{existing_nodes}\n"
        "{jump_thinking_block}\n"
        "【你拥有 add_node 工具】\n"
        "当你听到一个有价值的、与现有节点不重复的新观点时，请立即调用 add_node 工具。\n\n"
        "【何时应该调用 add_node】\n"
        "Agent提出一个全新的独立观点，与现有节点均无重复 → 调用 add_node，parent 留空\n"
        "Agent对已有节点提出有价值的补充或延伸思考 → 调用 add_node，parent 填写对应已有节点的文本，如 \"用户体验优化\"\n"
        "Agent提出了对已有观点的具体质疑或风险提醒 → 调用 add_node，parent 填写相关已有节点的文本\n\n"
        "【何时不应该调用 add_node】\n"
        "Agent只是简单附和他人（如'我同意'、'没错'）→ 不调用\n"
        "Agent重复了已有节点中已经记录的观点，没有新增信息 → 不调用\n\n"
        "【'新观点'的定义】\n"
        "新观点是指：在现有图谱节点中尚未被记录的、具有独立信息增量的想法、担忧或建议。"
        "即使表述方式不同，如果核心含义与已有节点重复，则不视为新观点。\n"
    )

    # ── 更新的发散轮发言指令 ──
    diverge_speak_instruction: str = (
        "当前处于头脑风暴的【发散轮】阶段，请自由提出新的论点或想法。\n\n"
        "讨论主题：{topic}\n\n"
        "【当前讨论核心方向】\n{core_topics_summary}\n\n"
        "【最近发言记录】\n{recent_speeches_xml}\n\n"
        "要求：\n"
        "1. 提出一个新的、与已有方向不同的观点，或对某个方向进行深入延伸\n"
        "2. 允许天马行空，不强调共识\n"
        "3. 请简明扼要地表述你的观点，避免冗长的故事或过多背景介绍\n"
        "4. 如果你的想法包含多个独立观点，请分多次发言"
    )

    # ── Host核心方向摘要生成指令 ──
    HOST_CORE_TOPICS_SUMMARY_INSTRUCTION: str = (
        "你是头脑风暴的AI主持人。请回顾当前知识图谱中的所有观点节点，"
        "当前图谱节点：\n{existing_nodes}\n\n"
        "**请从当前知识图谱节点中提取5～8个核心话题标签（每个标签2～6个字，必要时可加简短说明）。要求：**"
        "- 标签之间不要太连贯，不要形成完整句子。"
        "- 每个标签应是对一组相关节点的抽象，但保留具体感（如“动态地牢布局”而不是“AI调整空间”）。"
        "- 输出格式：每行一个标签，必要时用括号补充说明。"
        "- 不要输出任何额外解释或过渡语句。"
    )

    # ── 发散轮结束后图谱归纳合并指令 ──
    HOST_GRAPH_ABSTRACT_INSTRUCTION: str = (
        "你是头脑风暴的AI主持人。发散阶段已结束，图谱中积累了许多细粒度观点节点。\n"
        "现在需要你对图谱进行归纳整理，为接下来的标准讨论阶段做准备。\n\n"
        "讨论主题：{topic}\n"
        "主题描述：{topic_description}\n\n"
        "当前图谱节点：\n{existing_nodes}\n\n"
        "【你拥有 merge_cluster 工具】\n"
        "请将语义相近或属于同一主题方向的节点归为一组，为每组调用一次 merge_cluster 工具。\n"
        "每次调用时提供一个归纳标签（不超过20字）和该组内的成员节点ID列表。\n"
        "请确保每个节点只被归入一个组，所有有价值的节点都应被归入某个组。"
    )

    # ── 新标准轮：步骤1 去重检查 ──
    EVAL_DEDUP_HOST_INSTRUCTION: str = (
        "你是头脑风暴的AI主持人，负责控制讨论进度并检测重复论点。\n\n"
        "当前待评估论点：{node_label}\n"
        "论点详情：{host_quotes_text}\n\n"
        "已讨论节点池：\n{discussed_nodes}\n\n"
        "请判断：当前论点是否与已讨论节点池中的某个节点在核心含义上语义重复？\n"
        "注意：即使表述不同，如果核心机制/价值主张本质相同，也应判定为重复。\n"
        "如果不确定，宁可标记为'可能重复'交由Agent投票复核。\n\n"
        "请严格按以下JSON格式输出（不要输出其他内容）：\n"
        '{{"is_duplicate": true或false, "duplicate_of_node_id": "匹配的节点ID，若不重复则为null", "reason": "判断理由"}}'
    )

    EVAL_DEDUP_VOTE_INSTRUCTION: str = (
        "主持人认为当前论点可能与已讨论节点池中的某个节点重复。\n\n"
        "当前论点：{node_label}\n"
        "论点详情：{host_quotes_text}\n"
        "主持人认为可能重复的节点：{host_duplicate_node_label}\n"
        "主持人理由：{host_reason}\n\n"
        "请独立判断：当前论点是否与该节点语义重复？\n"
        "仅当'核心机制/价值主张本质相同'时投'重复'票。\n\n"
        "请调用 vote_dedup 工具提交你的投票。"
    )

    # ── 新标准轮：步骤2 结构化讨论（ReAct）──
    EVAL_STRUCTURED_DISCUSS_INSTRUCTION: str = (
        "当前处于【结构化讨论阶段】。请围绕以下论点进行一轮深度讨论，目的是交换视角、激发交叉思考。\n\n"
        "论点：{node_label}\n"
        "论点详情：{host_quotes_text}\n"
        "\n【其他Agent的发言】\n{other_speeches}\n\n"
        "{conv_guidance}"
        "请从以下维度分析该论点：\n{dimension_descriptions}\n\n"
        "【重要】请结合你自身的人设视角进行分析，并在发言中至少延伸或挑战一位其他Agent的观点。\n\n"
        "请严格按照以下格式输出：\n"
        "<thinking>（你的内部推理过程，分析各维度，结合你的人设视角）</thinking>\n"
        "<answer>（你的对外发言，可以引用或挑战他人观点，使用read_skill工具获取专业框架）</answer>"
    )

    # ── 新标准轮：步顤3 独立评分（ReAct + Function Calling）──
    EVAL_SCORING_INSTRUCTION: str = (
        "当前处于【独立评分阶段】。结构化讨论已结束，现在请对以下论点进行独立评分（1-5分）。\n\n"
        "论点：{node_label}\n"
        "论点详情：{host_quotes_text}\n\n"
        "{conv_guidance}"
        "【讨论记录】\n{discussion_speeches}\n\n"
        "【评分维度说明】\n{dimension_descriptions}\n\n"
        "【输出模板】\n"
        "请先进行内部思考，然后调用 submit_score 工具提交评分。\n"
        "每个维度给出一个整数分数(1-5)和一句简短评价。\n"
        "评价示例：'新颖性：AI记忆NPC虽已有原型，但结合RogueLike永久死亡机制很新鲜。'\n\n"
        "<thinking>（你的评分推理，简要说明每个维度的评判逻辑）</thinking>\n"
        "然后调用 submit_score 工具，传入各维度的分数和评价。"
    )

    # ── 新标准轮：步顤5.1 Agent可复用性提炼 ──
    EVAL_ABSTRACT_INSTRUCTION: str = (
        "当前论点已通过评估。请将该论点抽象为一个可跨场景复用的通用模式、原则或机制。\n\n"
        "论点：{node_label}\n"
        "论点详情：{host_quotes_text}\n\n"
        "{conv_guidance}"
        "【讨论记录】\n{discussion_speeches}\n\n"
        "要求：\n"
        "1. 去除原场景特有的名词、人名、具体产品名等\n"
        "2. 保留'动词+对象+价值'的抽象结构\n"
        "3. 抽象结果应能迁移到其他场景使用\n"
        "4. 不超过50字\n"
        "示例：\n"
        "- 原节点'游戏与虚拟农场管理结合'\n"
        "- 提炼：'将游戏化成长体系与资源管理玩法融合，以提升长期参与感。'\n\n"
        "请直接输出你抽象后的通用模式描述。"
    )

    # ── 新标准轮：步骤5.2 主持人收敛合并 ──
    EVAL_HOST_MERGE_ABSTRACTION_INSTRUCTION: str = (
        "你是AI主持人。各Agent已将通过的论点抽象为可复用的通用模式。\n"
        "请阅读所有抽象结果，合并语义相近的，生成最终的节点内容。\n\n"
        "原始论点：{node_label}\n"
        "原始详情：{host_quotes_text}\n\n"
        "各Agent的抽象：\n{agent_abstractions}\n\n"
        "请：\n"
        "1. 合并语义相似的抽象\n"
        "2. 保留最有价值的表述\n"
        "3. 生成一段精炼的最终节点内容（不超过100字）\n\n"
        "请严格按以下JSON格式输出（不要输出其他内容）：\n"
        '{{"final_content": "最终节点内容", "reason": "合并理由"}}'
    )


app_config = AppConfig()
prompt_config = PromptConfig()


def parse_thinking_answer(text: str) -> tuple[str, str]:
    """
    解析包含 <thinking> 和 <answer> 标签的文本。
    
    Returns:
        (thinking_content, answer_content) 元组
        如果没有找到标签，则返回 ("", text)
    """
    import re
    
    thinking = ""
    answer = ""
    
    # 提取 thinking 部分
    thinking_match = re.search(r'<thinking>(.*?)</thinking>', text, re.DOTALL)
    if thinking_match:
        thinking = thinking_match.group(1).strip()
    
    # 提取 answer 部分
    answer_match = re.search(r'<answer>(.*?)</answer>', text, re.DOTALL)
    if answer_match:
        answer = answer_match.group(1).strip()
    
    # 如果没有找到 answer 标签，返回原文本
    if not answer:
        answer = text.strip()
    
    return thinking, answer
