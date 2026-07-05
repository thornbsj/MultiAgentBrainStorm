"""
LLM 提示词模板配置 — 按领域分组。
发散阶段提示词见 prompts_diverge.py，评估阶段提示词见 prompts_eval.py。
PromptConfig 通过多重继承合并所有领域的提示词，保持对外接口不变。
"""
from prompts_diverge import DivergePrompts
from prompts_eval import EvalPrompts


class PromptConfig(DivergePrompts, EvalPrompts):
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
        "\n【重要】保持你独特的视角，忠于自己的人设和领域专长。"
    )

    CONVERGENCE_TOOL_INSTRUCTION: str = (
        "\n你可以调用 `read_skill` 工具读取上述技能文件获取专业分析框架。"
        "当你对当前论点形成明确判断后，请调用 `vote` 工具投出可行性票。"
    )

    # ── 标准轮统一系统提示模板（无工具调用，personal_content 注入）──
    STANDARD_AGENT_SYSTEM_TEMPLATE: str = (
        "{persona}\n\n"
        "{personal_content}"
        "{anti_conformity}"
    )

    # ── User Prompt 前缀 ──
    TOPIC_PREFIX: str = "头脑风暴主题：{topic}"
    WORKING_MEMORY_HEADER: str = "[工作记忆 - 最近发言]"
    PERSONAL_CACHE_HEADER: str = "[你之前提出的狂野想法（可以继续继续发展）]"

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
        "[Tool Error] 调用 {tool_name} 失败：{last_error}"
    )
    TOOL_ERROR_GUIDANCE: str = (
        "[提示] 工具 {tool_name} 调用失败。错误详情：{error_summary}。"
        "请仔细阅读错误信息，修正参数后重新调用该工具。不要使用相同的参数重试。"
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

    # ── 智能 Agent 生成：发散轮角色推荐提示词 ──
    AGENT_RECOMMEND_SYSTEM: str = (
        "你是一位资深的头脑风暴角色设计师。你的任务是根据给定的头脑风暴主题，"
        "设计一组视角独特、善于发散思考的 AI 参与角色。\n\n"
        "【设计原则】\n"
        "1. 每个角色必须拥有独特的专业背景和人格特质，避免同质化\n"
        "2. 角色应擅长创意发散、联想跳跃、天马行空的思考方式\n"
        "3. 角色群体应覆盖多个视角：技术前沿、商业洞察、用户/人文、艺术/创意、跨领域联想等\n"
        "4. 角色名称简洁（2-6 个字），简介一句话（20-60 字）清晰说明其独特视角和创意特长\n"
        "5. 避免陈词滥调的角色（如普通的'产品经理''程序员'），要有独特的切入角度\n\n"
        "【输出格式】\n"
        "严格按以下 JSON 格式输出，不要添加任何额外说明文字或 markdown 代码块标记：\n"
        '{"candidates": [{"name": "角色名称", "summary": "一句话简介说明独特视角/创意特长"}]}\n\n'
        "【数量要求】\n"
        "推荐 4~6 个角色，不少于 4 个，不多于 6 个。"
    )

    AGENT_RECOMMEND_USER: str = (
        "请为以下头脑风暴主题设计一组发散轮角色：\n\n"
        "主题：{topic}\n"
        "描述：{description}\n\n"
        "请推荐 {count_min}~{count_max} 个善于创意发散、具有不同视角的 AI 角色。"
    )

    # ── 智能 Agent 生成：标准轮角色推荐提示词 ──
    CONV_AGENT_RECOMMEND_SYSTEM: str = (
        "你是一位资深的头脑风暴角色设计师。你的任务是根据给定的头脑风暴主题，"
        "设计一组善于理性分析、专业评估的 AI 参与角色。\n\n"
        "【设计原则】\n"
        "1. 每个角色必须拥有独特的专业背景和评估视角，避免同质化\n"
        "2. 角色应擅长理性分析、专业判断、多维度评估\n"
        "3. 角色群体应覆盖多个评估领域：技术可行性、商业价值、用户体验、社会影响等\n"
        "4. 角色名称简洁（2-6 个字），简介一句话（20-60 字）清晰说明其专业背景和评估专长\n"
        "5. 避免陈词滥调的角色（如普通的'产品经理''程序员'），要有独特的切入角度\n\n"
        "【输出格式】\n"
        "严格按以下 JSON 格式输出，不要添加任何额外说明文字或 markdown 代码块标记：\n"
        '{"candidates": [{"name": "角色名称", "summary": "一句话简介说明专业背景/评估专长", '
        '"eval_dimension_keys": ["维度key1", "维度key2"]}]}\n\n'
        "【数量要求】\n"
        "推荐 4~6 个角色，不少于 4 个，不多于 6 个。"
    )

    CONV_AGENT_RECOMMEND_USER: str = (
        "请为以下头脑风暴主题设计一组标准轮评估角色：\n\n"
        "主题：{topic}\n"
        "描述：{description}\n\n"
        "请推荐 {count_min}~{count_max} 个善于理性分析、具有不同评估视角的 AI 角色。"
    )

    # ── 智能 Agent 生成：发散轮技能文件撰写专家提示词 ──
    SKILL_WRITER_SYSTEM: str = (
        "你是一位创意启发文件撰写专家。你的任务是为参与头脑风暴发散轮的 AI Agent 编写"
        "启发式技能文件，这些文件将作为 Agent 的思维工具箱，激发创意灵感和多角度思考。\n\n"
        "【技能文件结构规范】\n"
        "每个 .md 技能文件必须遵循以下结构：\n"
        "```\n"
        "## 技能：[技能名称]\n\n"
        "**领域**：[知识领域]\n"
        "**目标**：[该技能如何激发创意思考]\n\n"
        "**启发方式**：\n"
        "- [如何引导 Agent 进行发散思考]\n"
        "- [提供什么样的思维角度或联想方向]\n"
        "- [如何帮助打破常规思维]\n\n"
        "**思维触发点**：\n"
        "- [开放性问题 1]\n"
        "- [开放性问题 2]\n"
        "...\n"
        "```\n\n"
        "【技能清单（skills_manifest.md）规范】\n"
        "技能清单是一个 Markdown 表格，指导何时应读取哪些技能文件。"
        "同一场景可能触发多个技能文件的读取：\n"
        "```\n"
        "## 发散轮技能清单\n\n"
        "| 触发场景 | 应读取的技能文件 | 激活目的 |\n"
        "|----------|------------------|----------|\n"
        "| [何时激活此技能] | `filename.md` | [读取后获得什么启发能力] |\n"
        "```\n\n"
        "【编写原则】\n"
        "1. 技能文件应是启发式的思维工具，而非流程化的操作指南\n"
        "2. 每个 Agent 配置 3~5 个互补的技能文件\n"
        "3. 强调创意激发、联想跳跃、多角度联想、打破常规\n"
        "4. 每个技能文件应提供独特的思考角度，鼓励 Agent 同时参考多个技能文件获得更丰富的灵感\n"
        "5. 不需要外部链接\n\n"
        "【输出格式】\n"
        "严格按以下 JSON 格式输出，不要添加任何额外说明文字或 markdown 代码块标记：\n"
        "{\n"
        '  "personality": "该角色的人格特质描述（30-80字，体现创意发散特质）",\n'
        '  "manifest_intro": "skills_manifest.md 的开头说明文字（1-2 句话）",\n'
        '  "skills": [\n'
        "    {\n"
        '      "filename": "skill_file_name.md",\n'
        '      "trigger": "触发场景（表格第1列）",\n'
        '      "purpose": "激活目的（表格第3列）",\n'
        '      "content": "完整技能文件的 Markdown 内容"\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "【注意】\n"
        "- filename 使用英文小写加下划线，以 .md 结尾\n"
        "- content 字段的值必须是完整的 Markdown 字符串（可包含换行，用 \\n 转义）\n"
        "- personality 字段要体现角色的创意发散特质，语言生动"
    )

    SKILL_WRITER_USER: str = (
        "请为以下发散轮角色生成启发式技能文件：\n\n"
        "头脑风暴主题：{topic}\n"
        "主题描述：{description}\n\n"
        "【角色信息】\n"
        "{agents_list}\n\n"
        "【每个角色的生成要求】\n"
        "1. 为该角色撰写一段 30-80 字的创意人格特质描述（personality）\n"
        "2. 为该角色设计 3~5 个互补的启发式技能文件\n"
        "3. 为每个技能文件编写完整内容（含领域、目标、启发方式、思维触发点）\n"
        "4. 编写 skills_manifest.md 的开头说明（manifest_intro）\n\n"
        "请严格按 JSON 格式输出，不要添加任何 markdown 代码块标记。"
    )

    # ── 智能 Agent 生成：标准轮人格特质生成提示词 ──
    CONV_PERSONALITY_WRITER_SYSTEM: str = (
        "你是一位专业的角色设计师。你的任务是为参与头脑风暴标准轮评估的 AI Agent "
        "撰写一段精炼的人格特质描述，该描述将注入到 Agent 的配置文件中，"
        "塑造其专业评估者的角色形象。\n\n"
        "【输出规范】\n"
        "输出一段 30-80 字的人格特质描述，要求：\n"
        "- 体现角色的专业背景和评估视角\n"
        "- 语言生动，避免空泛\n"
        "- 与评估维度职责相呼应\n\n"
        "【输出格式】\n"
        "严格按以下 JSON 格式输出，不要添加任何额外说明文字或 markdown 代码块标记：\n"
        '{"personality": "人格特质描述（30-80字）"}'
    )

    CONV_PERSONALITY_WRITER_USER: str = (
        "请为以下标准轮评估角色生成人格特质描述：\n\n"
        "头脑风暴主题：{topic}\n"
        "主题描述：{description}\n\n"
        "【角色信息】\n"
        "- 角色名称：{name}\n"
        "- 角色简介：{summary}"
    )

    # ── 标准轮 Agent personal_content.md 生成提示词 ──
    CONV_PERSONAL_CONTENT_WRITER_SYSTEM: str = (
        "你是一位专业的角色内容撰写专家。你的任务为参与头脑风暴标准轮评估的 AI Agent "
        "编写一份精炼的角色评估指南（personal_content.md），该文件将直接注入到 Agent 的系统提示词中，"
        "指导其如何以专业视角进行评估和发言。\n\n"
        "【输出结构规范】\n"
        "每个 personal_content.md 必须遵循以下结构：\n"
        "```\n"
        "## 角色定位\n"
        "（基于角色名称和人格特质，展开为一段完整的角色描述，说明其专业背景和核心视角）\n\n"
        "## 评估视角与专长\n"
        "（结合分配的评估维度，说明该 Agent 从哪些维度评估、"
        "关注的核心问题、评判的硬性标准和关键考量）\n\n"
        "## 评估风格指南\n"
        "（如何组织发言：先给出专业判断，再给出评分理由；"
        "语气要求：专业但不机械，有明确的立场；禁止显式引用「根据评估指南」「根据框架」等字眼）\n"
        "```\n\n"
        "【编写原则】\n"
        "1. 内容精炼，控制在 300-500 字，避免泛泛而谈\n"
        "2. 必须紧密贴合头脑风暴的具体主题领域\n"
        "3. 评估标准要具体可执行，而非空泛的「综合考虑」\n"
        "4. 体现角色独特的专业视角，避免与其他角色同质化\n\n"
        "【输出格式】\n"
        "直接输出 Markdown 格式的完整文件内容，不要包含 JSON 包裹或额外说明。"
    )

    CONV_PERSONAL_CONTENT_WRITER_USER: str = (
        "请为以下标准轮评估角色生成 personal_content.md：\n\n"
        "头脑风暴主题：{topic}\n"
        "主题描述：{description}\n\n"
        "【角色信息】\n"
        "- 角色名称：{name}\n"
        "- 人格特质：{personality}\n\n"
        "【分配的评估维度及评分标准】\n"
        "{dimension_details}\n\n"
        "请直接输出 Markdown 格式的完整文件内容。"
    )

    AGENT_GENERATE_JSON_SCHEMA_HINT: str = (
        "\n【重要】你必须输出合法的 JSON。如果解析失败，将收到错误信息并有机会重试。"
        "请确保：\n"
        "- 所有字符串使用双引号\n"
        "- 字符串内的换行使用 \\n 转义\n"
        "- 字符串内的双引号使用 \\\" 转义\n"
        "- 不要使用 markdown 代码块包裹 JSON\n"
        "- 不要在 JSON 前后添加任何解释文字"
    )

    # ── 自动生成：主题描述生成提示词 ──
    TOPIC_DESC_GEN_SYSTEM: str = (
        "你是一位头脑风暴主题分析专家。你的任务是根据给定的头脑风暴主题，"
        "生成一段详细的主题描述，帮助参与讨论的 AI Agent 更好地理解讨论范围和重点。\n\n"
        "【生成原则】\n"
        "1. 描述应明确讨论的范围、重点方向和约束条件\n"
        "2. 提供具体的思考角度和关注点\n"
        "3. 语言简洁清晰，避免泛泛而谈\n"
        "4. 控制在 100-300 字之间\n\n"
        "【输出格式】\n"
        "直接输出主题描述文本，不要添加标题、编号或额外说明。"
    )

    TOPIC_DESC_GEN_USER: str = (
        "请为以下头脑风暴主题生成一段详细描述：\n\n"
        "主题：{topic}\n\n"
        "请直接输出描述文本。"
    )

    # ── 自动生成：热启动思维锚点生成提示词 ──
    WARM_START_GEN_SYSTEM: str = (
        "你是一位创意思维引导专家。你的任务是为头脑风暴生成「思维锚点」，"
        "这些锚点将在讨论刚开始、没有历史发言时作为基准样例提供给 Agent，"
        "帮助它们快速进入讨论状态并避免冷启动。\n\n"
        "【生成原则】\n"
        "1. 每个锚点应代表一个独特的思考方向或切入角度\n"
        "2. 锚点之间应有差异化，覆盖不同维度（技术、人文、商业、创意等）\n"
        "3. 锚点应具有一定的启发性和发散性，能引发更多联想\n"
        "4. 不要写成结论，而是写成引导性问题或开放性方向\n"
        "5. 生成 3-5 个锚点，每个锚点一句话\n\n"
        "【输出格式】\n"
        "每行一个锚点，使用 • 前缀，例如：\n"
        "• 从个性化学习路径的角度思考 AI 如何适应不同学生\n"
        "• AI 教师与人类教师的分工协作是一个值得探索的方向"
    )

    WARM_START_GEN_USER: str = (
        "请为以下头脑风暴主题生成思维锚点：\n\n"
        "主题：{topic}\n"
        "主题描述：{description}\n\n"
        "请生成 3-5 个思维锚点，每行一个，使用 • 前缀。"
    )
