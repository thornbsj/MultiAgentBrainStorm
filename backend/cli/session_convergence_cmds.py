"""Session convergence command."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .session import DebugSession

logger = logging.getLogger(__name__)


def _parse_convergence_args(args: str):
    """解析 /convergence 命令参数。

    返回 (topic, graph_path, traversal_order, conv_guidance, configure_dimensions)。
    """
    import shlex
    try:
        parsed = shlex.split(args)
    except ValueError:
        parsed = [args]

    topic = None
    graph_path = None
    traversal_order = "bottom_up"
    conv_guidance = ""
    configure_dimensions = False

    remaining_args = []
    i = 0
    while i < len(parsed):
        if parsed[i] == "--guidance" and i + 1 < len(parsed):
            conv_guidance = parsed[i + 1]
            i += 2
        elif parsed[i] == "--order" and i + 1 < len(parsed):
            traversal_order = parsed[i + 1]
            i += 2
        elif parsed[i] == "--dimensions":
            configure_dimensions = True
            i += 1
        else:
            remaining_args.append(parsed[i])
            i += 1

    if remaining_args:
        arg = remaining_args[0]
        if arg.endswith(".json") or "/" in arg or "\\" in arg:
            graph_path = arg
        else:
            topic = arg

    return topic, graph_path, traversal_order, conv_guidance, configure_dimensions


def _load_topic_from_graph(session, graph_path: str):
    """从图谱文件加载 topic 和 traversal_order，返回 (topic, traversal_order) 或 None。"""
    import json
    import os
    if not os.path.exists(graph_path):
        session.renderer.render_error(f"文件不存在: {graph_path}")
        return None
    with open(graph_path, "r", encoding="utf-8") as f:
        graph_data = json.load(f)
    topic_nodes = [n for n in graph_data.get("nodes", []) if n.get("type") == "topic"]
    topic = topic_nodes[0].get("label") if topic_nodes else None
    traversal_order = graph_data.get("traversal_order", "bottom_up")
    return topic, traversal_order


async def _get_convergence_guidance_and_dims(session, conv_guidance: str, configure_dimensions: bool):
    """交互式获取标准轮指导语和评分维度。"""
    from .dim_cmds import _interactive_dimension_config

    if not conv_guidance:
        try:
            guidance_input = await asyncio.get_event_loop().run_in_executor(
                None, input, "请输入标准轮指导性描述（可选，直接回车跳过）: "
            )
            conv_guidance = guidance_input.strip()
        except EOFError:
            pass

    eval_dimensions = None
    if configure_dimensions:
        eval_dimensions = await _interactive_dimension_config(session)
    elif not conv_guidance:
        try:
            dim_choice = await asyncio.get_event_loop().run_in_executor(
                None, input, "是否要配置评分维度？(y/N): "
            )
            if dim_choice.strip().lower() == "y":
                eval_dimensions = await _interactive_dimension_config(session)
        except EOFError:
            pass

    return conv_guidance, eval_dimensions


async def cmd_convergence(session: "DebugSession", args: str) -> None:
    """直接进入标准轮。参数可以是主题，也可以是知识图谱文件路径

    用法：
    /convergence [主题] [--guidance 指导语] [--order bottom_up|top_down] [--dimensions]
    /convergence /path/to/graph.json [--guidance 指导语] [--dimensions]
    """
    topic, graph_path, traversal_order, conv_guidance, configure_dimensions = (
        _parse_convergence_args(args)
    )

    if graph_path:
        result = _load_topic_from_graph(session, graph_path)
        if result is None:
            return
        topic, traversal_order = result

    # 如果当前有运行中的会话，先提示
    try:
        status = await session.rest_client.get_session()
        if status.get("status") in ("running", "paused"):
            session.renderer.render_error("请先重置当前会话: /quit 后重新启动")
            return
    except Exception as e:
        logger.debug(f"获取会话状态失败: {e}")

    conv_guidance, eval_dimensions = await _get_convergence_guidance_and_dims(
        session, conv_guidance, configure_dimensions
    )

    try:
        result = await session.rest_client.start_convergence_with_path(
            topic=topic, debug_mode=True, graph_path=graph_path,
            eval_traversal_order=traversal_order,
            conv_guidance=conv_guidance,
            eval_dimensions=eval_dimensions,
            enable_explicit_cache=session.config.enable_explicit_cache
        )
        session_id = result.get("session_id", "")
        topic_count = result.get("topic_count", 0)
        actual_topic = result.get("topic", topic or "未命名")
        order_label = "从下往上" if traversal_order == "bottom_up" else "从上往下"
        session._session_id = session_id

        guidance_hint = f" [指导: {conv_guidance[:30]}...]" if conv_guidance else ""
        dim_hint = f" [维度: {len(eval_dimensions)}个]" if eval_dimensions else ""
        session.renderer.render_info(
            f"已加载 {topic_count} 个论点 [{actual_topic}]，进入标准轮 "
            f"[会话: {session_id[:8]}...] [顺序: {order_label}]{guidance_hint}{dim_hint}"
        )
    except Exception as e:
        session.renderer.render_error(f"启动标准轮失败: {e}")
