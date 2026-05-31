"""
LangGraph状态机组装。
通过工厂函数注入所有依赖，返回可执行的CompiledGraph。

三阶段流程：
  phase_router (入口节点)
    ├─ [divergence] → diverge_round_start → diverge_agent_speak → diverge_host_extract → diverge_dedup → diverge_round_end
    │                                                                                             ├─ [继续] → diverge_round_start
    │                                                                                             └─ [终止] → sort_topics → phase_router
    ├─ [convergence] → eval_init → eval_node_start → eval_dedup_check → eval_dedup_vote → eval_structured_discuss → eval_scoring → eval_apply_threshold → eval_abstract → eval_host_merge → eval_next_node
    │                                                                                                                                                                                                                                                                                              └─ [下一节点/完成] → eval_next_node → ...
    └─ [done] → session_done → END
"""
from langgraph.graph import END, StateGraph

from config import prompt_config
from engine.nodes import (
    make_phase_router_node,
    make_init_root_nodes_node,
    make_diverge_round_start_node,
    make_diverge_agent_speak_node,
    make_diverge_host_extract_node,
    make_diverge_dedup_node,
    make_diverge_round_end_node,
    make_diverge_graph_abstract_node,
    make_sort_topics_node,
    make_review_topics_node,
    make_eval_init_node,
    make_eval_node_start_node,
    make_eval_dedup_check_node,
    make_eval_dedup_vote_node,
    make_eval_structured_discuss_node,
    make_eval_scoring_node,
    make_eval_apply_threshold_node,
    make_eval_abstract_node,
    make_eval_host_merge_node,
    make_eval_next_node_node,
    make_host_summarize_node,
    make_verdict_vote_node,
    make_generate_verdict_node,
    make_session_done_node,
)
from engine.state import BrainStormState
from routers.session import get_confirm_event, get_confirmed_topics, get_step_event


# ────────────────────────────────────────────────────────────────────────────
# 路由函数
# ────────────────────────────────────────────────────────────────────────────

def route_by_phase(state: BrainStormState) -> str:
    """根据 state['phase'] 路由到对应阶段。
    若正在等待用户确认论点（waiting_for_confirmation=True），直接跳到 review_topics。
    若 phase 为 divergence 但终止条件已满足（快照恢复场景），直接跳到 diverge_graph_abstract。
    """
    # 优先：等待用户确认论点（发散轮→标准轮过渡）
    if state.get("waiting_for_confirmation", False):
        return "waiting_for_confirmation"

    phase = state.get("phase", "divergence")
    if phase == "convergence":
        return "convergence"
    elif phase == "done":
        return "done"
    elif phase == "verdict":
        return "verdict"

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
    否则 → 继续
    """
    from models.session import SessionConfig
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


def route_after_dedup_check(state: BrainStormState) -> str:
    """
    去重检查后路由：
    - 主持人判定不重复 → eval_structured_discuss
    - 主持人判定可能重复 → eval_dedup_vote
    """
    dedup_result = state.get("eval_dedup_host_result", {})
    if not isinstance(dedup_result, dict):
        dedup_result = {}
    if dedup_result.get("is_duplicate", False):
        return "eval_dedup_vote"
    return "eval_structured_discuss"


def route_after_dedup_vote(state: BrainStormState) -> str:
    """
    去重投票后路由：
    - 投票确认重复 → eval_next_node（跳过后续步骤）
    - 投票未确认 → eval_structured_discuss
    """
    dedup_skip = state.get("_dedup_skip", False)
    if dedup_skip:
        return "eval_next_node"
    return "eval_structured_discuss"


def route_after_threshold(state: BrainStormState) -> str:
    """
    阈值判定后路由：
    - 通过 → eval_abstract
    - 未通过 → eval_next_node（跳过抽象步骤）
    """
    import logging
    logger = logging.getLogger(__name__)
    threshold_result = state.get("eval_threshold_result", {})
    passed = threshold_result.get("pass", False)
    logger.info(f"[route_after_threshold] eval_threshold_result: {threshold_result}, pass={passed}, routing to {'eval_abstract' if passed else 'eval_next_node'}")
    if passed:
        return "eval_abstract"
    return "eval_next_node"


def route_eval_next(state: BrainStormState) -> str:
    """
    评估下一个节点路由：
    - eval_current_node_index >= len(eval_node_queue) → phase_router
    - 否则 → eval_node_start
    """
    queue = state.get("eval_node_queue", [])
    idx = state.get("eval_current_node_index", 0)

    if idx >= len(queue):
        return "phase_router"
    return "eval_node_start"


def route_eval_node_start(state: BrainStormState) -> str:
    """
    评估节点开始路由：
    - 当前节点已被标记is_discarded 或 由host创建 → eval_next_node（跳过）
    - 否则 → eval_dedup_check
    """
    queue = state.get("eval_node_queue", [])
    idx = state.get("eval_current_node_index", 0)
    if idx >= len(queue):
        return "eval_next_node"

    node_id = queue[idx]
    graph_data = state.get("knowledge_graph", {})
    nodes = graph_data.get("nodes", [])
    node = next((n for n in nodes if n.get("id") == node_id), None)

    if node and (node.get("is_discarded", False) or node.get("created_by") == "host"):
        return "eval_next_node"
    return "eval_dedup_check"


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
    创建并编译BrainStorm三阶段状态机。

    流程：
    phase_router (入口节点)
      ├─ [divergence] → diverge_round_start → diverge_agent_speak → diverge_host_extract → diverge_dedup → diverge_round_end
      │                                        ├─ [继续] → diverge_round_start
      │                                        └─ [终止] → sort_topics → phase_router
      ├─ [convergence] → eval_init → eval_node_start → eval_dedup_check → eval_dedup_vote → eval_structured_discuss → eval_scoring → eval_apply_threshold → eval_abstract → eval_host_merge → eval_next_node
      │                                                                                                                                                                                                                                                                                     └─ [下一节点/完成] → eval_next_node → ...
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
    graph.add_node("diverge_agent_speak", make_diverge_agent_speak_node(llm_service, ws_hub, log_service, cfg, kg_service))
    graph.add_node("diverge_host_extract", make_diverge_host_extract_node(llm_service, kg_service, ws_hub, log_service, merger, cfg))
    graph.add_node("diverge_dedup", make_diverge_dedup_node(llm_service, cfg, merger))
    graph.add_node("diverge_round_end", make_diverge_round_end_node(ws_hub, _get_step_event))
    graph.add_node("diverge_graph_abstract", make_diverge_graph_abstract_node(llm_service, kg_service, persist_service, ws_hub, merger, cfg))
    graph.add_node("sort_topics", make_sort_topics_node())
    _get_confirmed_topics = get_confirmed_topics
    graph.add_node("review_topics", make_review_topics_node(ws_hub, _get_confirm_event, _get_confirmed_topics))

    # 标准轮（新节点评估阶段）
    graph.add_node("eval_init", make_eval_init_node(kg_service, ws_hub))
    graph.add_node("eval_node_start", make_eval_node_start_node(ws_hub))
    graph.add_node("eval_dedup_check", make_eval_dedup_check_node(llm_service, ws_hub, cfg))
    graph.add_node("eval_dedup_vote", make_eval_dedup_vote_node(llm_service, ws_hub, log_service, cfg))
    graph.add_node("eval_structured_discuss", make_eval_structured_discuss_node(llm_service, ws_hub, log_service, cfg))
    graph.add_node("eval_scoring", make_eval_scoring_node(llm_service, ws_hub, log_service, cfg))
    graph.add_node("eval_apply_threshold", make_eval_apply_threshold_node(kg_service, ws_hub, persist_service, cfg))
    graph.add_node("eval_abstract", make_eval_abstract_node(llm_service, ws_hub, log_service, cfg))
    graph.add_node("eval_host_merge", make_eval_host_merge_node(llm_service, kg_service, ws_hub, persist_service, cfg))
    graph.add_node("eval_next_node", make_eval_next_node_node(ws_hub, _get_step_event))

    # 裁决阶段节点
    graph.add_node("host_summarize", make_host_summarize_node(llm_service, ws_hub, cfg))
    graph.add_node("verdict_vote", make_verdict_vote_node(llm_service, ws_hub, log_service, cfg))
    graph.add_node("generate_verdict", make_generate_verdict_node(ws_hub))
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
        "verdict": "host_summarize",
    })

    # ── 发散轮流程 ────────────────────────────────────────────────────────
    graph.add_edge("init_root_nodes", "diverge_round_start")
    graph.add_edge("diverge_round_start", "diverge_agent_speak")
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

    # ── 节点评估（新标准轮）流程 ────────────────────────────────────────────
    graph.add_edge("eval_init", "eval_node_start")
    graph.add_conditional_edges("eval_node_start", route_eval_node_start, {
        "eval_dedup_check": "eval_dedup_check",
        "eval_next_node": "eval_next_node",
    })
    graph.add_conditional_edges("eval_dedup_check", route_after_dedup_check, {
        "eval_dedup_vote": "eval_dedup_vote",
        "eval_structured_discuss": "eval_structured_discuss",
    })
    graph.add_conditional_edges("eval_dedup_vote", route_after_dedup_vote, {
        "eval_next_node": "eval_next_node",
        "eval_structured_discuss": "eval_structured_discuss",
    })
    graph.add_edge("eval_structured_discuss", "eval_scoring")
    graph.add_edge("eval_scoring", "eval_apply_threshold")
    graph.add_conditional_edges("eval_apply_threshold", route_after_threshold, {
        "eval_abstract": "eval_abstract",
        "eval_next_node": "eval_next_node",
    })
    graph.add_edge("eval_abstract", "eval_host_merge")
    graph.add_edge("eval_host_merge", "eval_next_node")
    graph.add_conditional_edges("eval_next_node", route_eval_next, {
        "eval_node_start": "eval_node_start",
        "phase_router": "phase_router",
    })

    # ── 裁决流程 ──────────────────────────────────────────────────────────
    graph.add_edge("host_summarize", "verdict_vote")
    graph.add_edge("verdict_vote", "generate_verdict")
    graph.add_edge("generate_verdict", "session_done")
    graph.add_edge("session_done", END)

    return graph.compile()
