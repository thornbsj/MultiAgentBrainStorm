"""Session snapshot and graph save commands."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .session import DebugSession

logger = logging.getLogger(__name__)


async def cmd_save_graph(session: "DebugSession", args: str) -> None:
    """保存知识图谱到本地"""
    import os
    from config import app_config

    save_path = args.strip()
    if not save_path:
        # 默认保存到 data/ 目录下
        os.makedirs(app_config.DATA_DIR, exist_ok=True)
        save_path = os.path.join(app_config.DATA_DIR, "knowledge_graph_export.json")

    try:
        actual_path = await session.rest_client.save_graph(save_path)
        session.renderer.render_info(f"知识图谱已保存到: {actual_path}")
    except Exception as e:
        session.renderer.render_error(f"保存失败: {e}")


async def cmd_snapshot_save(session: "DebugSession", args: str) -> None:
    """保存当前会话的完整快照

    用法：
    /snapshot-save [快照名称]

    快照名称可选，如果不提供则自动生成时间戳名称。
    快照包含：知识图谱、会话状态、LLM调用历史、Agent行动日志
    """
    if not session._session_id:
        session.renderer.render_error("没有活跃的会话")
        return

    snapshot_name = args.strip()

    try:
        result = await session.rest_client.save_snapshot(
            session_id=session._session_id,
            snapshot_name=snapshot_name
        )
        session.renderer.render_info(result.get("message", "快照已保存"))
        session.renderer.render_info(f"快照目录: {result.get('snapshot_dir', '')}")
        next_action = result.get("next_action", "")
        if next_action:
            session.renderer.render_info(f"下一步: {next_action}")
    except Exception as e:
        session.renderer.render_error(f"保存快照失败: {e}")


async def cmd_snapshot_load(session: "DebugSession", args: str) -> None:
    """加载快照并恢复会话（自动恢复执行）

    用法：
    /snapshot-load <会话ID> <快照名称>

    注意：加载快照前需要先退出当前会话（/quit）
    加载后会自动从快照状态恢复图执行，到达第一个暂停点后等待用户操作。
    """
    parts = args.strip().split()
    if len(parts) < 2:
        session.renderer.render_error("用法: /snapshot-load <会话ID> <快照名称>")
        return

    session_id = parts[0]
    snapshot_name = parts[1]

    try:
        # 1. 加载快照
        result = await session.rest_client.load_snapshot(
            session_id=session_id,
            snapshot_name=snapshot_name
        )
        session.renderer.render_info(result.get("message", "快照已加载"))

        # 更新当前会话 ID
        session_state = result.get("session_state", {})
        session._session_id = session_state.get("session_id", session_id)

        _render_snapshot_state(session, session_state, result)

        # 2. 自动恢复图执行
        resume_result = await session.rest_client.resume_snapshot(
            session_id=session_id,
            snapshot_name=snapshot_name
        )
        session.renderer.render_info(resume_result.get("message", "已恢复执行"))
        session.renderer.render_info("等待执行到达第一个暂停点...")

    except Exception as e:
        session.renderer.render_error(f"加载快照失败: {e}")


def _render_snapshot_state(session, session_state: dict, result: dict) -> None:
    """渲染快照恢复后的状态信息。"""
    renderer = session.renderer
    renderer.render_info(f"  阶段: {session_state.get('phase', '')}")
    renderer.render_info(f"  发散轮: {session_state.get('div_round', 0)}")
    renderer.render_info(f"  主题: {session_state.get('topic', '')}")

    next_hint = result.get("next_action_hint", "")
    if next_hint:
        renderer.render_info(f"  下一步: {next_hint}")

    renderer.render_info("")
    renderer.render_info("正在从快照恢复执行...")


async def cmd_snapshot_delete(session: "DebugSession", args: str) -> None:
    """删除快照

    用法：
    /snapshot-delete <会话ID> <快照名称>

    删除指定的快照，此操作不可撤销。
    """
    parts = args.strip().split()
    if len(parts) < 2:
        session.renderer.render_error("用法: /snapshot-delete <会话ID> <快照名称>")
        return

    session_id = parts[0]
    snapshot_name = parts[1]

    try:
        result = await session.rest_client.delete_snapshot(
            session_id=session_id,
            snapshot_name=snapshot_name
        )
        session.renderer.render_info(result.get("message", f"快照 {snapshot_name} 已删除"))
    except Exception as e:
        session.renderer.render_error(f"删除快照失败: {e}")


async def cmd_snapshot_list(session: "DebugSession", args: str) -> None:
    """列出所有快照

    用法：
    /snapshot-list [会话ID]

    如果不提供会话ID，则列出所有会话的快照。
    """
    session_id = args.strip()

    try:
        result = await session.rest_client.list_snapshots(session_id)
        snapshots = result.get("snapshots", [])
        _render_snapshot_list(session, snapshots)
    except Exception as e:
        session.renderer.render_error(f"列出快照失败: {e}")


def _render_snapshot_list(session, snapshots: list) -> None:
    """渲染快照列表。"""
    renderer = session.renderer
    if not snapshots:
        renderer.render_info("没有找到快照")
        return

    renderer.render_info(f"共找到 {len(snapshots)} 个快照：")
    renderer.render_info("")

    for snap in snapshots:
        _render_single_snapshot(renderer, snap)


def _render_single_snapshot(renderer, snap: dict) -> None:
    """渲染单个快照信息。"""
    meta = snap.get("state_summary", {})
    stats = snap.get("stats", {})
    next_action = snap.get("next_action", "")

    renderer.render_info(
        f"  [{snap.get('session_id', '')}] {snap.get('snapshot_name', '')}"
    )
    renderer.render_info(f"    时间: {snap.get('created_at', '')}")

    round_info = _build_round_info(meta)
    renderer.render_info(f"    {round_info}")

    if next_action:
        renderer.render_info(f"    下一步: {next_action}")

    renderer.render_info(
        f"    图谱: {stats.get('graph_nodes_count', 0)} 节点, "
        f"{stats.get('graph_edges_count', 0)} 边"
    )
    renderer.render_info(
        f"    LLM调用: {stats.get('llm_calls_count', 0)}, "
        f"行动: {stats.get('action_log_count', 0)}"
    )
    renderer.render_info("")


def _build_round_info(meta: dict) -> str:
    """构建回合信息字符串。"""
    div_round = meta.get("div_round", 0)
    macro_idx = meta.get("current_macro_index", 0)
    micro_round = meta.get("current_micro_round", 0)
    eval_idx = meta.get("eval_current_cluster_index", 0)
    eval_queue_len = meta.get("eval_cluster_queue_length", 0)

    round_info = f"阶段: {meta.get('phase', '')}"
    if div_round:
        round_info += f", 发散轮: {div_round}"
    if eval_queue_len:
        round_info += f", 评估簇: {eval_idx + 1}/{eval_queue_len}"
    if macro_idx or micro_round:
        round_info += f", 大回合: {macro_idx + 1}, 小回合: {micro_round}"
    return round_info
