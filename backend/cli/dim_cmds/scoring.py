"""Graph scoring commands."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..session import DebugSession

logger = logging.getLogger(__name__)


async def cmd_score_graph(session: "DebugSession", args: str) -> None:
    """计算知识图谱质量评分

    用法：
    /score-graph

    计算发散轮语义指标（SD/ACD）和标准轮评估指标（DC）。
    需要知识图谱非空，发散轮指标需调用嵌入向量 API，可能耗时较长。
    """
    try:
        graph_data = await session.rest_client.get_graph()
        nodes = graph_data.get("nodes", [])
        if not nodes:
            session.renderer.render_error("知识图谱为空，无法计算评分。请先运行一次头脑风暴会话。")
            return
    except Exception as e:
        session.renderer.render_error(f"无法加载知识图谱: {e}")
        return

    session.renderer.render_info("正在计算图谱评分（可能需要 30–60 秒）...")
    try:
        result = await session.rest_client.score_graph()
        div = result.get("divergence", {})
        conv = result.get("convergence", {})
        if not div.get("computable") and not conv.get("computable"):
            session.renderer.render_warning(
                "两项指标均无法计算：\n"
                f"  发散轮：{div.get('reason', '未知原因')}\n"
                f"  标准轮：{conv.get('reason', '未知原因')}"
            )
            return
        session.renderer.render_graph_score(result)
    except Exception as e:
        session.renderer.render_error(f"图谱评分失败: {e}")
