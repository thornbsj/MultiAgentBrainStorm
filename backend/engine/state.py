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
    phase: str                        # "divergence" | "convergence" | "done"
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

    # ── 两阶段流程控制 ─────────────────────────────────────────────────────
    sorted_topics: list               # 排序后的论点队列
    current_macro_index: int           # 当前大回合索引（正在讨论第几个论点）
    current_micro_round: int           # 当前小回合数

    # ── 发散轮追踪 ────────────────────────────────────────────────────────
    div_round: int                     # 当前发散轮轮次
    div_strategy: str                  # 当前轮策略: "diverge" | "deep_cultivate"
    no_new_ideas_streak: int           # 连续无新观点的轮次计数
    kg_node_count: int                 # 知识图谱中非根节点数（用于 max_raw_ideas 终止条件）

    # ── 发散轮历史 ─────────────────────────────────────────────────────
    diverge_speech_history: List[List[Dict[str, Any]]]  # 按轮次存储的格式化输出历史
    diverge_free_speech_history: List[List[Dict[str, Any]]]  # 按轮次存储的自由发言历史

    # ── 当轮深挖内容（临时字段，深挖节点写入，格式化输出节点读取）──
    _current_round_deep_dives: List[Dict[str, Any]]

    # ── 发散轮→标准轮过渡确认 ─────────────────────────────────────────────
    waiting_for_confirmation: bool     # 是否正在等待用户确认（发散轮→标准轮过渡时）
    confirmed_topics: list             # 用户确认/编辑后的论点列表

    # ── 按簇批量评估（替换旧逐节点字段）──────────────────────────────
    eval_cluster_queue: List[Dict[str, Any]]   # 簇队列 [{cluster_node_id, member_node_ids, abstract_label}]
    eval_current_cluster_index: int            # 当前簇索引
    eval_cluster_speeches: List[Dict[str, Any]]  # 当前簇讨论发言（含dimension标签）
    eval_cluster_scores: List[Dict[str, Any]]   # 当前簇所有节点评分
    eval_cluster_abstractions: List[Dict[str, Any]]  # 当前簇Agent复用性总结
    eval_representative_nodes: List[Dict[str, Any]]  # 跨簇传递的代表性节点 {node_id, label, scores_summary}
    eval_dimension_speech_history: Dict[str, List[Dict[str, Any]]]  # 按维度key索引的跨簇发言历史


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
        div_round=0,
        div_strategy="diverge",
        no_new_ideas_streak=0,
        kg_node_count=0,
        diverge_speech_history=[],
        diverge_free_speech_history=[],
        _current_round_deep_dives=[],
        waiting_for_confirmation=False,
        confirmed_topics=[],
        eval_cluster_queue=[],
        eval_current_cluster_index=0,
        eval_cluster_speeches=[],
        eval_cluster_scores=[],
        eval_cluster_abstractions=[],
        eval_representative_nodes=[],
        eval_dimension_speech_history={},
    )
