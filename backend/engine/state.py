from typing import Any, Dict, List, Optional
from typing_extensions import TypedDict


class BrainStormState(TypedDict):
    """
    LangGraph状态机的核心状态。
    所有字段使用可JSON序列化的基础类型，便于LangGraph checkpointing。
    模型对象在节点函数中动态反序列化。
    """

    # ── 会话基础信息 ─────────────────────────────────────────────────────
    session_id: str
    topic: str
    topic_description: str              # 发散轮主题详细描述
    warm_start_anchors: str              # 热启动思维锚点（冷启动时作为基准样例）

    # ── 回合控制 ─────────────────────────────────────────────────────────
    round: int                        # 当前回合数（从1开始）
    mode: str                         # "diverge" | "standard"
    phase: str                        # "divergence" | "convergence" | "done" (verdict deprecated)
    is_paused: bool                   # 是否暂停

    # ── Agent状态列表（序列化为dict列表）─────────────────────────────────
    agents_div: List[Dict[str, Any]]   # 发散轮 Agent: List[AgentState.model_dump()]
    agents_conv: List[Dict[str, Any]]  # 标准轮 Agent: List[AgentState.model_dump()]

    # ── 知识图谱（序列化为dict）──────────────────────────────────────────
    knowledge_graph: Dict[str, Any]   # KnowledgeGraph.model_dump()

    # ── 当前回合数据（每轮开始时重置）────────────────────────────────────
    current_speeches: List[Dict[str, Any]]      # List[Speech.model_dump()]

    # ── 会话配置（序列化为dict）──────────────────────────────────────────
    config: Dict[str, Any]            # SessionConfig.model_dump()

    # ── 图谱新增变更（用于WebSocket通知前端高亮）─────────────────────────
    last_graph_changes: Dict[str, Any]   # {"new_nodes": [...], "new_edges": [...]}

    # ── 三阶段流程控制 ─────────────────────────────────────────────────────
    sorted_topics: list               # 排序后的论点队列
    current_macro_index: int           # 当前大回合索引（正在讨论第几个论点）
    current_micro_round: int           # 当前小回合数

    # ── 主持人和裁决 ──────────────────────────────────────────────────────
    host_decisions: list               # 主持人决策记录
    verdict_votes: list                # 裁决投票记录
    final_verdicts: list               # 最终决议

    # ── 发散轮追踪 ────────────────────────────────────────────────────────
    div_round: int                     # 当前发散轮轮次
    no_new_ideas_streak: int           # 连续无新观点的轮次计数
    kg_node_count: int                 # 知识图谱中非根节点数（用于 max_raw_ideas 终止条件）

    # ── 发散轮核心方向摘要与历史 ─────────────────────────────────────────────
    core_topics_summary: str                        # Host每轮提炼后生成的核心方向摘要文本
    diverge_speech_history: List[List[Dict[str, Any]]]  # 按轮次存储的发言历史

    # ── 发散轮→标准轮过渡确认 ─────────────────────────────────────────────
    waiting_for_confirmation: bool     # 是否正在等待用户确认（发散轮→标准轮过渡时）
    confirmed_topics: list             # 用户确认/编辑后的论点列表

    # ── 节点评估（替换旧convergence）────────────────────────────────────────
    eval_node_queue: List[str]          # 待评估节点ID有序列表
    eval_current_node_index: int        # 当前评估节点在queue中的索引
    eval_current_round: int             # 当前节点讨论轮次
    eval_speeches: List[Dict[str, Any]] # 当前节点讨论发言
    eval_voted_agent_ids: List[str]     # 当前节点已投票的Agent ID

    # ── 新标准轮评估流程字段 ─────────────────────────────────────────────────
    eval_discussed_nodes: List[Dict[str, Any]]  # 已遍历节点池 {node_id, label, description}
    eval_dedup_host_result: Dict[str, Any]      # 主持人去重判定结果
    eval_dedup_votes: List[Dict[str, Any]]       # Agent去重投票记录
    eval_dedup_voted_agent_ids: List[str]        # 已投去重票的Agent ID
    eval_scores: List[Dict[str, Any]]            # 维度评分收集器
    eval_agent_abstractions: List[Dict[str, Any]]  # Agent可复用性提炼结果
    eval_threshold_result: Dict[str, Any]          # 阈值判定结果（pass + 各维度均分）
    _dedup_skip: bool                              # 内部标记：跳过去重后续步骤


def make_initial_state(
    session_id: str,
    topic: str,
    agents_div_data: List[Dict[str, Any]],
    agents_conv_data: List[Dict[str, Any]],
    config_data: Dict[str, Any],
) -> BrainStormState:
    """创建初始状态"""
    from models.graph_models import KnowledgeGraph
    return BrainStormState(
        session_id=session_id,
        topic=topic,
        topic_description=config_data.get("topic_description", ""),
        warm_start_anchors=config_data.get("warm_start_anchors", ""),
        round=0,
        mode="diverge" if config_data.get("enable_diverge_mode", True) else "standard",
        phase="divergence",
        is_paused=False,
        agents_div=agents_div_data,
        agents_conv=agents_conv_data,
        knowledge_graph=KnowledgeGraph().model_dump(),
        current_speeches=[],
        config=config_data,
        last_graph_changes={"new_nodes": [], "new_edges": []},
        sorted_topics=[],
        current_macro_index=0,
        current_micro_round=0,
        host_decisions=[],
        verdict_votes=[],
        final_verdicts=[],
        div_round=0,
        no_new_ideas_streak=0,
        kg_node_count=0,
        core_topics_summary="",
        diverge_speech_history=[],
        waiting_for_confirmation=False,
        confirmed_topics=[],
        eval_node_queue=[],
        eval_current_node_index=0,
        eval_current_round=0,
        eval_speeches=[],
        eval_voted_agent_ids=[],
        eval_discussed_nodes=[],
        eval_dedup_host_result={},
        eval_dedup_votes=[],
        eval_dedup_voted_agent_ids=[],
        eval_scores=[],
        eval_agent_abstractions=[],
        eval_threshold_result={},
        _dedup_skip=False,
    )
