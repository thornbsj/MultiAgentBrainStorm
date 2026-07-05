"""
发散阶段（Diverge Phase）LLM 提示词模板。
"""


class DivergePrompts:
    """发散阶段提示词模板：深挖、策略规则、格式化输出等。"""

    DIVERGE_RULES: str = (
        "\n【发散轮规则】请结合你自己的人设，从你自身领域的角度看待问题。\n"
        "你需要提交 **2个观点**：\n"
        "1. **1个原创观点**（source_type 为 original）：基于你的独立思考，提出的全新想法。\n"
        "2. **1个衍生观点**（source_type 为 derivative）：基于你在深挖阶段探索的节点进行衍生。\n"
        "   衍生操作可以是：极端放大、彻底反转、跨领域嫁接、或从意想不到的角度切入。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。\n"
        "请使用 submit_viewpoints 工具提交你的观点。"
    )

    # ── 策略模式规则（动态生成）──

    DIVERGE_STRATEGY_RULES: str = (
        "\n【发散轮·发散策略】当前知识图谱需要拓宽视野、探索更多方向。\n"
        "你需要提交：\n"
        "1. **2个原创观点**（source_type 为 original）：基于你的独立思考，提出不同方向的全新想法。\n"
        "2. **可选 1个衍生观点**（source_type 为 derivative）：如果你在深挖阶段发现了值得延展的灵感，"
        "可以额外提交 1 个衍生观点（极端放大、彻底反转、跨领域嫁接等）。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。\n"
        "请使用 submit_viewpoints 工具提交你的观点。"
    )

    DEEP_CULTIVATE_STRATEGY_RULES: str = (
        "\n【发散轮·垂直深耕策略】当前知识图谱需要向下深挖、延伸已有观点的链路。\n"
        "你需要提交：\n"
        "1. **2个衍生观点**（source_type 为 derivative）：基于你在深挖阶段探索的节点进行深度衍生。"
        "可以从不同角度衍生（如极端放大、彻底反转、跨领域嫁接、或意想不到的角度），"
        "两个衍生观点可以基于同一个深挖节点。\n"
        "2. **可选 1个原创观点**（source_type 为 original）：如果你在深挖过程中产生了全新的灵感，"
        "可以额外提交 1 个原创观点。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。\n"
        "请使用 submit_viewpoints 工具提交你的观点。"
    )

    @staticmethod
    def build_diverge_strategy_rules(max_original: int, max_derivative: int) -> str:
        """动态生成分散策略的系统提示词规则。"""
        lines = ["\n【发散轮·发散策略】当前知识图谱需要拓宽视野、探索更多方向。", "你需要提交："]
        idx = 1
        if max_original > 0:
            lines.append(
                f"{idx}. **{max_original}个原创观点**（source_type 为 original）："
                "基于你的独立思考，提出不同方向的全新想法。"
            )
            idx += 1
        if max_derivative > 0:
            lines.append(
                f"{idx}. **{max_derivative}个衍生观点**（source_type 为 derivative）："
                "如果你在深挖阶段发现了值得延展的灵感，"
                f"可以额外提交最多 {max_derivative} 个衍生观点（极端放大、彻底反转、跨领域嫁接等）。"
            )
            idx += 1
        lines.append("想法可以荒谬、不连贯，鼓励创意爆发。")
        lines.append("请使用 submit_viewpoints 工具提交你的观点。")
        return "\n".join(lines)

    @staticmethod
    def build_deep_cultivate_strategy_rules(max_derivative: int, max_original: int) -> str:
        """动态生成垂直深耕策略的系统提示词规则。"""
        lines = ["\n【发散轮·垂直深耕策略】当前知识图谱需要向下深挖、延伸已有观点的链路。", "你需要提交："]
        idx = 1
        if max_derivative > 0:
            lines.append(
                f"{idx}. **{max_derivative}个衍生观点**（source_type 为 derivative）："
                "基于你在深挖阶段探索的节点进行深度衍生。"
                "可以从不同角度衍生（如极端放大、彻底反转、跨领域嫁接、或意想不到的角度），"
                f"最多提交 {max_derivative} 个衍生观点，可以基于同一个深挖节点。"
            )
            idx += 1
        if max_original > 0:
            lines.append(
                f"{idx}. **{max_original}个原创观点**（source_type 为 original）："
                "如果你在深挖过程中产生了全新的灵感，"
                f"可以额外提交最多 {max_original} 个原创观点。"
            )
            idx += 1
        lines.append("想法可以荒谬、不连贯，鼓励创意爆发。")
        lines.append("请使用 submit_viewpoints 工具提交你的观点。")
        return "\n".join(lines)

    # 深挖思考引导 — 发散策略（拓宽视野）
    DIVERGE_THINKING_RULES_BROADEN: str = (
        "\n【深挖思考·发散模式】当前策略侧重拓宽视野，探索更多方向。\n"
        "请仔细浏览当前的知识图谱，你可以：\n"
        "- 选择 1 个最感兴趣的节点进行深挖，从该节点出发寻找新方向；\n"
        "- 或者不选择任何节点，完全自由地发散思考，提出全新的方向。\n"
        "重点关注：哪些方向尚未被充分覆盖？有没有被忽视的维度？\n"
        "从你的专业视角进行发散式思考：\n"
        "联想、类比、跨领域迁移，寻找全新的切入点。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。不需要分点列举，用自然语言自由发挥。"
    )

    # 深挖思考引导 — 垂直深耕策略（向下挖掘）
    DIVERGE_THINKING_RULES_DEEPEN: str = (
        "\n【深挖思考·深耕模式】当前策略侧重向下深挖，延伸已有观点的链路。\n"
        "请仔细浏览当前的知识图谱，选择 **1~2个** 你认为最有深挖潜力的节点。\n"
        "重点关注：哪些节点已有子节点但仍有纵深空间？哪些观点可以被进一步推演？\n"
        "选定后，从你的专业视角进行深度挖掘：\n"
        "极端放大某个要素、彻底反转前提假设、跨领域嫁接机制、或从意想不到的角度切入。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。不需要分点列举，用自然语言自由发挥。"
    )

    # 深挖阶段指令 — 发散策略
    DIVERGE_DEEP_DIVE_INSTRUCTION_BROADEN: str = (
        "当前处于头脑风暴的【深挖阶段·发散模式】。\n\n"
        "讨论主题：{topic}\n"
        "主题描述：{topic_description}\n\n"
        "【当前知识图谱】\n{kg_tree}\n\n"
        "【当前策略】发散 — 需要拓宽视野，探索更多方向。\n"
        "要求：\n"
        "请仔细浏览上述知识图谱，你可以：\n"
        "- 选择 1 个最感兴趣的节点，调用 select_node 工具从该节点出发进行发散思考；\n"
        "- 或者不选择任何节点，直接输出你的自由发散思考（不调用 select_node）。\n"
        "关注尚未被充分覆盖的方向，寻找被忽视的维度和全新的切入点。\n"
        "从你的专业视角进行发散式思考，自由地表达你的想法、联想、疑问或灵感。\n"
        "不需要格式化输出，不需要分点列举，用自然语言自由发挥即可。"
    )

    # 深挖阶段指令 — 垂直深耕策略
    DIVERGE_DEEP_DIVE_INSTRUCTION_DEEPEN: str = (
        "当前处于头脑风暴的【深挖阶段·垂直深耕模式】。\n\n"
        "讨论主题：{topic}\n"
        "主题描述：{topic_description}\n\n"
        "【当前知识图谱】\n{kg_tree}\n\n"
        "【当前策略】垂直深耕 — 需要向下延伸已有观点的链路。\n"
        "要求：\n"
        "请仔细浏览上述知识图谱，选择 **1~2个** 你认为最有纵深挖掘潜力的节点。\n"
        "你可以选择 2 个不同的节点分别从不同角度深挖，也可以选择 1 个节点进行深度推演。\n"
        "关注那些已有子节点但仍有深层空间的观点，对其进行极端推演或角度转换。\n"
        "从你的专业视角进行深度挖掘，自由地表达你的想法、联想、疑问或灵感。\n"
        "不需要格式化输出，不需要分点列举，用自然语言自由发挥即可。\n\n"
        "【重要】你**必须**调用 select_node 工具来提交你选择的节点和深挖内容（每选一个节点调用一次）。"
        "请选择图谱中的具体观点节点（node_开头的节点），不要选择主题根节点。"
    )

    # 格式化输出指令 — 发散策略
    diverge_speak_instruction_broaden: str = (
        "当前处于头脑风暴的【发散轮·格式化输出】阶段（发散策略）。\n"
        "请根据你在深挖阶段的思考，整理出结构化的观点，并调用 submit_viewpoints 工具提交。\n\n"
        "讨论主题：{topic}\n\n"
        "【你在深挖阶段的思考】\n{deep_dive_text}\n\n"
        "【当前知识图谱】\n{kg_tree}\n\n"
        "【当前策略】发散 — 需要拓宽视野\n"
        "要求：\n"
        "你需要提交：\n"
        "1. **2个原创观点**（source_type 为 original）：提出不同方向的全新想法。\n"
        "2. **可选 1个衍生观点**（source_type 为 derivative）：基于知识图谱中的某个节点进行衍生（如有灵感）。\n"
        "   衍生观点**必须**填写 parent_node_id 参数，值为衍生来源节点的 ID（如 node_xxxxxxxx）。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。"
    )

    # 格式化输出指令 — 垂直深耕策略
    diverge_speak_instruction_deepen: str = (
        "当前处于头脑风暴的【发散轮·格式化输出】阶段（垂直深耕策略）。\n"
        "请根据你在深挖阶段的思考，整理出结构化的观点，并调用 submit_viewpoints 工具提交。\n\n"
        "讨论主题：{topic}\n\n"
        "【你在深挖阶段的思考】\n{deep_dive_text}\n\n"
        "【当前知识图谱】\n{kg_tree}\n\n"
        "【当前策略】垂直深耕 — 需要向下深挖延伸\n"
        "要求：\n"
        "你需要提交：\n"
        "1. **2个衍生观点**（source_type 为 derivative）：基于知识图谱中的节点进行深度衍生。"
        "可以从不同角度衍生（极端放大、彻底反转、跨领域嫁接等），"
        "两个衍生观点可以基于同一个节点，也可以选择不同节点。\n"
        "   衍生观点**必须**填写 parent_node_id 参数，值为衍生来源节点的 ID（如 node_xxxxxxxx）。\n"
        "2. **可选 1个原创观点**（source_type 为 original）：如果你产生了全新灵感，可以额外提交。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。"
    )

    @staticmethod
    def build_diverge_speak_instruction_broaden(
        topic: str, deep_dive_text: str, kg_tree: str,
        max_original: int, max_derivative: int,
    ) -> str:
        """动态生成分散策略的格式化输出指令。"""
        header = (
            "当前处于头脑风暴的【发散轮·格式化输出】阶段（发散策略）。\n"
            "请根据你在深挖阶段的思考，整理出结构化的观点，并调用 submit_viewpoints 工具提交。\n\n"
            f"讨论主题：{topic}\n\n"
            f"【你在深挖阶段的思考】\n{deep_dive_text}\n\n"
            f"【当前知识图谱】\n{kg_tree}\n\n"
            "【当前策略】发散 — 需要拓宽视野\n"
            "要求：\n"
            "你需要提交：\n"
        )
        parts = []
        idx = 1
        if max_original > 0:
            parts.append(
                f"{idx}. **{max_original}个原创观点**（source_type 为 original）："
                "提出不同方向的全新想法。"
            )
            idx += 1
        if max_derivative > 0:
            parts.append(
                f"{idx}. **{max_derivative}个衍生观点**（source_type 为 derivative）："
                "基于知识图谱中的某个节点进行衍生（如有灵感）。\n"
                "   衍生观点**必须**填写 parent_node_id 参数，值为衍生来源节点的 ID（如 node_xxxxxxxx）。"
            )
            idx += 1
        footer = "想法可以荒谬、不连贯，鼓励创意爆发。"
        return header + "\n".join(parts) + "\n" + footer

    @staticmethod
    def build_diverge_speak_instruction_deepen(
        topic: str, deep_dive_text: str, kg_tree: str,
        max_derivative: int, max_original: int,
    ) -> str:
        """动态生成垂直深耕策略的格式化输出指令。"""
        header = (
            "当前处于头脑风暴的【发散轮·格式化输出】阶段（垂直深耕策略）。\n"
            "请根据你在深挖阶段的思考，整理出结构化的观点，并调用 submit_viewpoints 工具提交。\n\n"
            f"讨论主题：{topic}\n\n"
            f"【你在深挖阶段的思考】\n{deep_dive_text}\n\n"
            f"【当前知识图谱】\n{kg_tree}\n\n"
            "【当前策略】垂直深耕 — 需要向下深挖延伸\n"
            "要求：\n"
            "你需要提交：\n"
        )
        parts = []
        idx = 1
        if max_derivative > 0:
            parts.append(
                f"{idx}. **{max_derivative}个衍生观点**（source_type 为 derivative）："
                "基于知识图谱中的节点进行深度衍生。"
                "可以从不同角度衍生（极端放大、彻底反转、跨领域嫁接等），"
                "多个衍生观点可以基于同一个节点，也可以选择不同节点。\n"
                "   衍生观点**必须**填写 parent_node_id 参数，值为衍生来源节点的 ID（如 node_xxxxxxxx）。"
            )
            idx += 1
        if max_original > 0:
            parts.append(
                f"{idx}. **{max_original}个原创观点**（source_type 为 original）："
                "如果你产生了全新灵感，可以额外提交。"
            )
            idx += 1
        footer = "想法可以荒谬、不连贯，鼓励创意爆发。"
        return header + "\n".join(parts) + "\n" + footer

    # 启航轮规则（第一轮，Agent 输出 3 个原创观点）
    DIVERGE_LAUNCH_RULES: str = (
        "\n【启航轮规则】这是头脑风暴的第一轮，知识图谱尚为空白。\n"
        "请结合你自己的人设，从不同角度提出 **3个** 你最相信、最希望被深入探索的起点论点。\n"
        "这3个论点应覆盖不同的思考方向，避免雷同。\n"
        "source_type 均设为 original。\n"
        "请使用 submit_viewpoints 工具提交你的观点。"
    )

    # ── 深挖阶段规则：引导 Agent 选择知识图谱节点并进行深挖 ──
    DIVERGE_THINKING_RULES: str = (
        "\n【深挖思考引导】请仔细浏览当前的知识图谱，选择一个你最感兴趣、"
        "最想从你自身领域角度深入探索的节点。\n"
        "关注每个节点的【子节点数量】——数量少说明该方向还未被充分探索，"
        "可能更有深挖价值。\n"
        "选定后，从你的专业视角对该节点进行深度挖掘：\n"
        "极端放大、彻底反转、跨领域嫁接、或从意想不到的角度切入。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。不需要分点列举，用自然语言自由发挥。"
    )

    # 深挖阶段指令（展示知识图谱树，要求 Agent 选择节点深挖）
    DIVERGE_DEEP_DIVE_INSTRUCTION: str = (
        "当前处于头脑风暴的【深挖阶段】。\n\n"
        "讨论主题：{topic}\n"
        "主题描述：{topic_description}\n\n"
        "【当前知识图谱】\n{kg_tree}\n\n"
        "要求：\n"
        "请仔细浏览上述知识图谱，选择一个你最感兴趣、最想从你自身领域角度深入探索的节点。\n"
        "关注每个节点的【子节点数量】——数量少说明该方向还未被充分探索，可能更有深挖价值。\n"
        "选定后，从你的专业视角对该节点进行深度挖掘，自由地表达你的想法、联想、疑问或灵感。\n"
        "不需要格式化输出，不需要分点列举，用自然语言自由发挥即可。"
    )

    # 启航轮指令（第一轮，无深挖，直接提交起点论点）
    DIVERGE_LAUNCH_INSTRUCTION: str = (
        "当前处于头脑风暴的【启航轮】，这是头脑风暴的第一步，知识图谱尚为空白。\n\n"
        "讨论主题：{topic}\n"
        "主题描述：{topic_description}\n\n"
        "要求：\n"
        "请根据你的人设和专业背景，从不同角度提出 **3个** 你最相信、最希望被深入探索的起点论点。\n"
        "这3个论点应覆盖不同的思考方向，为你的专业领域开辟独特的探索路径。\n"
        "请使用 submit_viewpoints 工具提交。"
    )

    # ── 启航轮主持人精选指令 ──
    HOST_CURATION_INSTRUCTION: str = (
        "你是一场头脑风暴的AI主持人。启航轮中各Agent共提出了以下起点论点，"
        "需要你从中精选出最有价值的 {max_nodes} 个，作为后续深挖的基础。\n\n"
        "讨论主题：{topic}\n\n"
        "【候选论点列表】\n{viewpoints_list}\n\n"
        "【精选标准】\n"
        "1. 优先选择视角独特、差异化明显的论点\n"
        "2. 确保精选结果覆盖多个不同的思考方向\n"
        "3. 保留最具探索价值和启发性的论点\n"
        "4. 去除与其他论点高度重叠的论点\n\n"
        "请调用 submit_selections 工具提交你精选的论点 ID 列表。"
    )

    # ── 发散轮格式化输出指令 ──
    diverge_speak_instruction: str = (
        "当前处于头脑风暴的【发散轮·格式化输出】阶段。\n"
        "请根据你在深挖阶段的思考，整理出结构化的观点，并调用 submit_viewpoints 工具提交。\n\n"
        "讨论主题：{topic}\n\n"
        "【你在深挖阶段的思考】\n{deep_dive_text}\n\n"
        "要求：\n"
        "你需要提交 **2个观点**：\n"
        "1. **1个原创观点**（source_type 为 original）：基于你的独立思考，提出的全新想法。\n"
        "2. **1个衍生观点**（source_type 为 derivative）：基于你深挖的节点进行衍生。\n"
        "   衍生观点的 parent 将自动关联到你深挖的节点，不需要在参数中声明。\n"
        "想法可以荒谬、不连贯，鼓励创意爆发。"
    )

    # ── 发散轮结束后图谱归纳合并指令 ──
    HOST_GRAPH_ABSTRACT_INSTRUCTION: str = (
        "你是头脑风暴的AI主持人。发散阶段已结束，图谱中积累了许多观点节点。\n"
        "现在需要你对图谱的【顶级节点】进行归纳整理，为接下来的标准讨论阶段做准备。\n"
        "顶级节点是指直接挂在主题下的第一层节点，每个顶级节点可能还有若干子节点。\n\n"
        "讨论主题：{topic}\n"
        "主题描述：{topic_description}\n\n"
        "当前图谱顶级节点（仅第一层）：\n{existing_nodes}\n\n"
        "【你拥有 merge_cluster 工具】\n"
        "请将语义相近或属于同一主题方向的顶级节点归为一组，为每组调用一次 merge_cluster 工具。\n"
        "每次调用时提供一个归纳标签（不超过20字）和该组内的顶级节点ID列表。\n"
        "子节点会自动跟随其父节点所在的组，不需要也不应该单独处理子节点。\n"
        "请确保每个顶级节点只被归入一个组，所有顶级节点都应被归入某个组。"
    )
