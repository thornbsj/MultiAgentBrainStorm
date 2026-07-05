"""
发散轮辅助函数 — 兼容层。

所有实现已拆分至：
- diverge_agent_calls.py  (Agent 调用)
- diverge_format.py       (发言组装与格式化)
- diverge_curation.py     (策展相关)

本文件仅做 re-export，保证其他模块的 import 路径不受影响。
"""

# ── Agent 调用 ──────────────────────────────────────────────────────
from .diverge_agent_calls import (
    _extract_node_id_from_text,
    _build_deep_dive_tools,
    _call_deep_dive_agent,
    _call_diverge_agent,
)

# ── 发言组装与格式化 ────────────────────────────────────────────────
from .diverge_format import (
    _build_kg_tree_text,
    _append_tree_lines,
    _calculate_acd,
    _assemble_deep_dives,
    _assemble_diverge_speeches,
)

# ── 策展相关 ────────────────────────────────────────────────────────
from .diverge_curation import (
    _run_phase_3,
    _run_host_curation,
    _run_two_phase_pipeline,
    _finalize_host_extract,
    _diverge_host_extract_executor,
)

__all__ = [
    # diverge_agent_calls
    "_extract_node_id_from_text",
    "_build_deep_dive_tools",
    "_call_deep_dive_agent",
    "_call_diverge_agent",
    # diverge_format
    "_build_kg_tree_text",
    "_append_tree_lines",
    "_calculate_acd",
    "_assemble_deep_dives",
    "_assemble_diverge_speeches",
    # diverge_curation
    "_run_phase_3",
    "_run_host_curation",
    "_run_two_phase_pipeline",
    "_finalize_host_extract",
    "_diverge_host_extract_executor",
]
