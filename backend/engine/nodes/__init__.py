"""
engine.nodes — LangGraph 节点工厂函数包。

从原始 nodes.py 拆分而来，所有公共工厂函数均从此处重新导出，
保持对外接口不变：  from engine.nodes import make_xxx_node
"""

from .utils import make_phase_router_node, make_init_root_nodes_node, make_session_done_node
from .diverge import (
    make_diverge_round_start_node, make_diverge_deep_dive_node,
    make_diverge_agent_speak_node, route_diverge_round,
    make_diverge_host_extract_node, make_diverge_dedup_node,
    make_diverge_round_end_node,
)
from .transition import make_diverge_graph_abstract_node, make_sort_topics_node
from .review import make_review_topics_node
from .eval import (
    make_eval_init_node, make_eval_cluster_start_node,
    make_eval_cluster_threshold_node, make_eval_select_representative_node,
    make_eval_cluster_abstract_node, make_eval_cluster_merge_node,
    make_eval_next_cluster_node,
)
from .eval_discuss import (
    make_eval_cluster_discuss_node, make_eval_cluster_scoring_node,
)

__all__ = [
    "make_phase_router_node",
    "make_init_root_nodes_node",
    "make_session_done_node",
    "make_diverge_round_start_node",
    "make_diverge_deep_dive_node",
    "route_diverge_round",
    "make_diverge_agent_speak_node",
    "make_diverge_host_extract_node",
    "make_diverge_dedup_node",
    "make_diverge_round_end_node",
    "make_diverge_graph_abstract_node",
    "make_sort_topics_node",
    "make_review_topics_node",
    "make_eval_init_node",
    "make_eval_cluster_start_node",
    "make_eval_next_cluster_node",
    "make_eval_cluster_discuss_node",
    "make_eval_cluster_scoring_node",
    "make_eval_cluster_threshold_node",
    "make_eval_select_representative_node",
    "make_eval_cluster_abstract_node",
    "make_eval_cluster_merge_node",
]
