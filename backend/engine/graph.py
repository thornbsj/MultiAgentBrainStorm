"""
LangGraph状态机组装。
通过工厂函数注入所有依赖，返回可执行的CompiledGraph。

两阶段流程：
  phase_router (入口节点)
    ├─ [divergence] → diverge_round_start
    │                   ├─ [启航轮 round=1] → diverge_agent_speak
    │                   └─ [深挖轮 round≥2] → diverge_deep_dive → diverge_agent_speak
    │                 → diverge_host_extract → diverge_dedup → diverge_round_end
    │                                                                                             ├─ [继续] → diverge_round_start
    │                                                                                             └─ [终止] → sort_topics → phase_router
    ├─ [convergence] → eval_init → eval_cluster_start → eval_cluster_discuss → eval_cluster_scoring
    │                   → eval_cluster_threshold → eval_select_representative → eval_cluster_abstract
    │                   → eval_cluster_merge → eval_next_cluster
    │                       ├─ [还有簇] → eval_cluster_start
    │                       └─ [完成] → phase_router
    └─ [done] → session_done → END
"""
from langgraph.graph import END, StateGraph

from config import prompt_config
from engine.nodes import (
    make_phase_router_node,
    make_init_root_nodes_node,
    make_diverge_round_start_node,
    make_diverge_deep_dive_node,
    make_diverge_agent_speak_node,
    route_diverge_round,
    make_diverge_host_extract_node,
    make_diverge_dedup_node,
    make_diverge_round_end_node,
    make_diverge_graph_abstract_node,
    make_sort_topics_node,
    make_review_topics_node,
    make_eval_init_node,
    make_eval_cluster_start_node,
    make_eval_cluster_discuss_node,
    make_eval_cluster_scoring_node,
    make_eval_cluster_threshold_node,
    make_eval_select_representative_node,
    make_eval_cluster_abstract_node,
    make_eval_cluster_merge_node,
    make_eval_next_cluster_node,
    make_session_done_node,
)
from engine.state import BrainStormState
from routers.session import get_confirm_event, get_confirmed_topics, get_step_event
from routers.session.state import get_forced_phase, clear_forced_phase

# ────────────────────────────────────────────────────────────────────────────
# 路由函数
# ────────────────────────────────────────────────────────────────────────────

def route_by_phase(state: BrainStormState) -> str:
    """根据 state['phase'] 路由到对应阶段。
    若正在等待用户确认论点（waiting_for_confirmation=True），直接跳到 review_topics。
    若 phase 为 divergence 但终止条件已满足（快照恢复场景），直接跳到 diverge_graph_abstract。
    若存在 _forced_phase，优先响应强制跳转。
    """
    # 最高优先级：强制阶段跳转
    forced = get_forced_phase()
    if forced:
        if forced == "convergence":
            clear_forced_phase()
            return "convergence"
        elif forced == "done":
            clear_forced_phase()
            return "done"

    # 次优先：等待用户确认论点（发散轮→标准轮过渡）
    if state.get("waiting_for_confirmation", False):
        return "waiting_for_confirmation"

    phase = state.get("phase", "divergence")
    if phase == "convergence":
        return "convergence"
    elif phase == "done":
        return "done"

    # divergence: 检查终止条件是否已经满足
    config_data = state.get("config", {})
    max_div_rounds = config_data.get("max_div_rounds", 3)
    max_raw_ideas = config_data.get("max_raw_ideas", 20)
    div_round = state.get("div_round", 0)
    kg_node_count = state.get("kg_node_count", 0)
    no_new_ideas_streak = state.get("no_new_ideas_streak", 0)

    should_stop = (
        div_round >= max_div_rounds
        or kg_node_count >= max_raw_ideas
        or no_new_ideas_streak >= 2
    )
    if should_stop:
        return "divergence_ending"
    return "divergence"


def route_diverge_end(state: BrainStormState) -> str:
    """
    检查发散轮终止条件：
    - div_round >= max_div_rounds → 终止
    - kg_node_count >= max_raw_ideas → 终止
    - no_new_ideas_streak >= 2 → 终止
    - _forced_phase 已设置 → 强制终止
    否则 → 继续
    """
    # 强制阶段跳转：若已设置 _forced_phase，立即终止发散轮
    if get_forced_phase():
        return "sort_topics"

    config_data = state.get("config", {})
    max_div_rounds = config_data.get("max_div_rounds", 3)
    max_raw_ideas = config_data.get("max_raw_ideas", 20)

    div_round = state.get("div_round", 0)
    kg_node_count = state.get("kg_node_count", 0)
    no_new_ideas_streak = state.get("no_new_ideas_streak", 0)

    should_stop = (
        div_round >= max_div_rounds
        or kg_node_count >= max_raw_ideas
        or no_new_ideas_streak >= 2
    )

    if should_stop:
        return "sort_topics"
    return "diverge_round_start"


def route_eval_cluster_start(state: BrainStormState) -> str:
    """
    簇评估开始路由：
    - 当前簇无有效子节点 → eval_next_cluster（跳过）
    - baseline 模式 → eval_cluster_scoring（跳过讨论）
    - 正常模式 → eval_cluster_discuss
    """
    queue = state.get("eval_cluster_queue", [])
    idx = state.get("eval_current_cluster_index", 0)
    if idx >= len(queue):
        return "eval_next_cluster"

    cluster = queue[idx]
    member_ids = cluster.get("member_node_ids", [])
    graph_data = state.get("knowledge_graph", {})
    nodes = graph_data.get("nodes", [])
    node_map = {n.get("id"): n for n in nodes}

    # 检查是否所有成员节点都已被丢弃
    valid_members = [
        mid for mid in member_ids
        if mid in node_map and not node_map[mid].get("is_discarded", False)
    ]
    if not valid_members:
        return "eval_next_cluster"

    # baseline 模式跳过讨论，直接打分
    config_data = state.get("config", {})
    if config_data.get("baseline_mode", False):
        return "eval_cluster_scoring"
    return "eval_cluster_discuss"


def route_eval_next_cluster(state: BrainStormState) -> str:
    """
    下一簇路由：
    - eval_current_cluster_index >= len(eval_cluster_queue) → phase_router
    - 否则 → eval_cluster_start
    """
    queue = state.get("eval_cluster_queue", [])
    idx = state.get("eval_current_cluster_index", 0)

    if idx >= len(queue):
        return "phase_router"
    return "eval_cluster_start"


# ────────────────────────────────────────────────────────────────────────────
# 图构建
# ────────────────────────────────────────────────────────────────────────────

def create_brainstorm_graph(
    llm_service,
    ws_hub,
    kg_service,
    log_service,
    persist_service,
    merger,
    confirm_event_getter=None,
    step_event_getter=None,
):
    """
    创建并编译BrainStorm两阶段状态机。

    流程：
    phase_router (入口节点)
      ├─ [divergence] → diverge_round_start
      │                   ├─ [启航轮] → diverge_agent_speak
      │                   └─ [深挖轮] → diverge_deep_dive → diverge_agent_speak
      │                 → diverge_host_extract → diverge_dedup → diverge_round_end
      │                                             ├─ [继续] → diverge_round_start
      │                                             └─ [终止] → diverge_graph_abstract → sort_topics → review_topics → phase_router
      ├─ [convergence] → eval_init → ... → phase_router
      └─ [done] → session_done → END
    """
    cfg = prompt_config
    _get_confirm_event = confirm_event_getter or get_confirm_event
    _get_step_event = step_event_getter or get_step_event
    graph = StateGraph(BrainStormState)

    # ── 注册节点 ──────────────────────────────────────────────────────────
    # 入口/路由
    graph.add_node("phase_router", make_phase_router_node(ws_hub))

    # 发散轮节点
    graph.add_node("init_root_nodes", make_init_root_nodes_node(llm_service, kg_service, ws_hub, cfg))
    graph.add_node("diverge_round_start", make_diverge_round_start_node(ws_hub))
    graph.add_node("diverge_deep_dive", make_diverge_deep_dive_node(llm_service, ws_hub, log_service, kg_service))
    graph.add_node("diverge_agent_speak", make_diverge_agent_speak_node(llm_service, ws_hub, log_service, cfg, kg_service))
    graph.add_node("diverge_host_extract", make_diverge_host_extract_node(llm_service, kg_service, ws_hub, log_service, merger, cfg))
    graph.add_node("diverge_dedup", make_diverge_dedup_node(llm_service, cfg, merger))
    graph.add_node("diverge_round_end", make_diverge_round_end_node(ws_hub, _get_step_event, kg_service))
    graph.add_node("diverge_graph_abstract", make_diverge_graph_abstract_node(llm_service, kg_service, persist_service, ws_hub, merger, cfg))
    graph.add_node("sort_topics", make_sort_topics_node())
    _get_confirmed_topics = get_confirmed_topics
    graph.add_node("review_topics", make_review_topics_node(ws_hub, _get_confirm_event, _get_confirmed_topics))

    # 标准轮（按簇批量评估阶段）
    graph.add_node("eval_init", make_eval_init_node(kg_service, ws_hub, persist_service))
    graph.add_node("eval_cluster_start", make_eval_cluster_start_node(ws_hub))
    graph.add_node("eval_cluster_discuss", make_eval_cluster_discuss_node(llm_service, ws_hub, log_service, cfg))
    graph.add_node("eval_cluster_scoring", make_eval_cluster_scoring_node(llm_service, ws_hub, log_service, cfg))
    graph.add_node("eval_cluster_threshold", make_eval_cluster_threshold_node(kg_service, ws_hub, persist_service, cfg))
    graph.add_node("eval_select_representative", make_eval_select_representative_node(llm_service, ws_hub, cfg))
    graph.add_node("eval_cluster_abstract", make_eval_cluster_abstract_node(llm_service, ws_hub, log_service, cfg))
    graph.add_node("eval_cluster_merge", make_eval_cluster_merge_node(llm_service, kg_service, ws_hub, persist_service, cfg))
    graph.add_node("eval_next_cluster", make_eval_next_cluster_node(ws_hub, _get_step_event))

    graph.add_node("session_done", make_session_done_node(ws_hub, persist_service))

    # ── 入口 ──────────────────────────────────────────────────────────────
    graph.set_entry_point("phase_router")

    # ── phase_router 条件路由 ─────────────────────────────────────────────
    graph.add_conditional_edges("phase_router", route_by_phase, {
        "divergence": "init_root_nodes",
        "divergence_ending": "diverge_graph_abstract",
        "waiting_for_confirmation": "review_topics",
        "convergence": "eval_init",
        "done": "session_done",
    })

    # ── 发散轮流程 ────────────────────────────────────────────────────────
    graph.add_edge("init_root_nodes", "diverge_round_start")
    graph.add_conditional_edges("diverge_round_start", route_diverge_round, {
        "diverge_agent_speak": "diverge_agent_speak",
        "diverge_deep_dive": "diverge_deep_dive",
    })
    graph.add_edge("diverge_deep_dive", "diverge_agent_speak")
    graph.add_edge("diverge_agent_speak", "diverge_host_extract")
    graph.add_edge("diverge_host_extract", "diverge_dedup")
    graph.add_edge("diverge_dedup", "diverge_round_end")
    graph.add_conditional_edges("diverge_round_end", route_diverge_end, {
        "diverge_round_start": "diverge_round_start",
        "sort_topics": "diverge_graph_abstract",
    })
    graph.add_edge("diverge_graph_abstract", "sort_topics")
    graph.add_edge("sort_topics", "review_topics")
    graph.add_edge("review_topics", "phase_router")

    # ── 按簇批量评估（标准轮）流程 ─────────────────────────────────────────
    graph.add_edge("eval_init", "eval_cluster_start")
    graph.add_conditional_edges("eval_cluster_start", route_eval_cluster_start, {
        "eval_cluster_discuss": "eval_cluster_discuss",
        "eval_cluster_scoring": "eval_cluster_scoring",
        "eval_next_cluster": "eval_next_cluster",
    })
    graph.add_edge("eval_cluster_discuss", "eval_cluster_scoring")
    graph.add_edge("eval_cluster_scoring", "eval_cluster_threshold")
    graph.add_edge("eval_cluster_threshold", "eval_select_representative")
    graph.add_edge("eval_select_representative", "eval_cluster_abstract")
    graph.add_edge("eval_cluster_abstract", "eval_cluster_merge")
    graph.add_edge("eval_cluster_merge", "eval_next_cluster")
    graph.add_conditional_edges("eval_next_cluster", route_eval_next_cluster, {
        "eval_cluster_start": "eval_cluster_start",
        "phase_router": "phase_router",
    })

    # ── 收尾 ──────────────────────────────────────────────────────────────
    graph.add_edge("session_done", END)

    return graph.compile()
