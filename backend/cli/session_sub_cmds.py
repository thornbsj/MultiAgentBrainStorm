"""Session sub-commands: confirm, convergence, baseline."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .session import DebugSession

logger = logging.getLogger(__name__)


async def _async_input(prompt: str) -> str:
    """异步获取用户输入。"""
    return (await asyncio.get_event_loop().run_in_executor(
        None, input, prompt
    )).strip()


def _normalize_topics(topics: list) -> list:
    """标准化论点格式为可编辑字典列表。"""
    editable = []
    for t in topics:
        if isinstance(t, dict):
            editable.append({
                "id": t.get("id", ""),
                "label": t.get("label", str(t)),
                "source_agents": t.get("source_agents", []),
                "div_round": t.get("div_round", 0),
            })
        else:
            editable.append({
                "id": str(t), "label": str(t),
                "source_agents": [], "div_round": 0,
            })
    return editable


async def _review_edit_action(session, editable: list, action: str) -> bool:
    """处理单个编辑操作，返回 True 表示继续循环，False 表示应退出。"""
    renderer = session.renderer
    n = len(editable)
    if action == "e":
        await _handle_edit_topic(session, editable, n)
    elif action == "d":
        await _handle_delete_topic(session, editable, n)
    elif action == "u":
        await _handle_move_up(session, editable, n)
    elif action == "v":
        await _handle_move_down(session, editable, n)
    elif action == "r":
        await _handle_reorder(session, editable, n)
    else:
        renderer.render_info("未知操作，请重新选择")
    return True


async def _handle_edit_topic(session, editable: list, n: int) -> None:
    """编辑论点标题。"""
    renderer = session.renderer
    try:
        idx = int(await _async_input(f"  要编辑的论点编号 [1-{n}]: ")) - 1
        if 0 <= idx < n:
            new_label = (await _async_input(f"  新标题 (当前: {editable[idx]['label']}): "))
            if new_label:
                editable[idx]["label"] = new_label
                renderer.render_info("  已更新")
            else:
                renderer.render_info("  未更改")
        else:
            renderer.render_error(f"无效的编号，请输入 1-{n} 范围内的数字")
    except ValueError:
        renderer.render_error("请输入有效数字")


async def _handle_delete_topic(session, editable: list, n: int) -> None:
    """删除论点。"""
    renderer = session.renderer
    try:
        idx = int(await _async_input(f"  要删除的论点编号 [1-{n}]: ")) - 1
        if 0 <= idx < n:
            renderer.render_info(f"  已删除: {editable.pop(idx)['label']}")
        else:
            renderer.render_error(f"无效的编号，请输入 1-{n} 范围内的数字")
    except ValueError:
        renderer.render_error("请输入有效数字")


async def _handle_move_up(session, editable: list, n: int) -> None:
    """上移论点。"""
    renderer = session.renderer
    try:
        idx = int(await _async_input(f"  要上移的论点编号 [2-{n}]: ")) - 1
        if 0 < idx < n:
            editable[idx - 1], editable[idx] = editable[idx], editable[idx - 1]
            renderer.render_info(f"  已上移: {editable[idx - 1]['label']}")
        else:
            renderer.render_error("无效的编号（已置顶或列表为空）")
    except ValueError:
        renderer.render_error("请输入有效数字")


async def _handle_move_down(session, editable: list, n: int) -> None:
    """下移论点。"""
    renderer = session.renderer
    try:
        idx = int(await _async_input(f"  要下移的论点编号 [1-{n - 1}]: ")) - 1
        if 0 <= idx < n - 1:
            editable[idx], editable[idx + 1] = editable[idx + 1], editable[idx]
            renderer.render_info(f"  已下移: {editable[idx + 1]['label']}")
        else:
            renderer.render_error("无效的编号（已置底或列表为空）")
    except ValueError:
        renderer.render_error("请输入有效数字")


async def _handle_reorder(session, editable: list, n: int) -> None:
    """重新排序论点。"""
    renderer = session.renderer
    try:
        order_str = await _async_input(
            f"  请输入新顺序（空格分隔的编号，如 {', '.join(str(i) for i in range(1, n + 1))}）: "
        )
        order = [int(x) - 1 for x in order_str.split()]
        if len(order) == n and sorted(order) == list(range(n)):
            editable[:] = [editable[i] for i in order]
            renderer.render_info("  已重新排序")
        else:
            renderer.render_error("顺序无效，请确保包含所有编号且不重复")
    except ValueError:
        renderer.render_error("请输入有效的编号序列")


async def _interactive_review_loop(session, editable: list) -> None:
    """交互式论点审查循环。"""
    while True:
        session.renderer.render_info("")
        session.renderer.render_info("[bold]=== 论点审查 ===[/bold]")
        session.renderer.render_info("操作: 编辑标题(e) 删除(d) 上移(u) 下移(v) 重新排序(r) 确认并提交(done)")
        session.renderer.render_info("或直接输入 /confirm [--guidance 描述] [--dimensions] 快速确认")

        for idx, topic in enumerate(editable, 1):
            agents = ", ".join(topic.get("source_agents", [])) or "-"
            session.renderer.render_info(
                f"  {idx}. [{topic['label']}] (来源: {agents}, 轮次: {topic.get('div_round', '-')})"
            )

        try:
            action = (await _async_input("请选择操作: ")).lower()
        except EOFError:
            break

        if not action or action == "done":
            if not editable:
                session.renderer.render_error("至少需要保留一个论点")
                continue
            break

        if action.startswith("/"):
            await _confirm_submit(session, editable, action)
            return

        await _review_edit_action(session, editable, action)


async def cmd_confirm(session: "DebugSession", args: str) -> None:
    """确认发散轮论点，触发引擎进入标准轮

    用法：
    /confirm [--guidance 指导语] [--dimensions]

    不带参数时进入交互式论点审查（可编辑/删除/排序）。
    """
    import shlex

    # 解析参数
    try:
        parsed = shlex.split(args)
    except ValueError:
        parsed = [args] if args else []

    conv_guidance = ""
    configure_dimensions = False

    i = 0
    while i < len(parsed):
        if parsed[i] == "--guidance" and i + 1 < len(parsed):
            conv_guidance = parsed[i + 1]
            i += 2
        elif parsed[i] == "--dimensions":
            configure_dimensions = True
            i += 1
        else:
            i += 1

    if not session._session_id:
        session.renderer.render_error("没有活跃的会话")
        return

    # 获取论点列表
    topics = session._pending_review_topics
    if not topics:
        try:
            status = await session.rest_client.get_session()
            topics = status.get("sorted_topics", [])
        except Exception as e:
            logger.debug(f"获取会话状态失败: {e}")

    if not topics:
        session.renderer.render_error("暂无可确认的论点，请先等待发散轮完成")
        return

    editable = _normalize_topics(topics)
    await _interactive_review_loop(session, editable)
    await _confirm_submit(session, editable, None)


async def _confirm_submit(
    session: "DebugSession",
    topics: list,
    slash_cmd: str | None = None,
) -> None:
    """提交论点确认。slash_cmd 为可选的 /confirm 命令字符串。"""
    import shlex
    from .dim_cmds import _interactive_dimension_config

    conv_guidance, configure_dimensions = _parse_confirm_args(slash_cmd)

    # 如果未通过 --guidance 指定，交互式询问
    if not conv_guidance and not slash_cmd:
        conv_guidance = await _prompt_guidance()

    # 交互式配置评分维度
    eval_dimensions = await _maybe_configure_dimensions(
        session, configure_dimensions, conv_guidance, slash_cmd
    )

    try:
        result = await session.rest_client.confirm_topics(
            session._session_id, topics, conv_guidance=conv_guidance,
            eval_dimensions=eval_dimensions
        )
        session._pending_review_topics = []
        count = result.get("topic_count", len(topics))
        guidance_hint = f" [指导: {conv_guidance[:30]}...]" if conv_guidance else ""
        dim_hint = f" [维度: {len(eval_dimensions)}个]" if eval_dimensions else ""
        session.renderer.render_info(f"已确认 {count} 个论点，正在进入标准轮...{guidance_hint}{dim_hint}")
    except Exception as e:
        session.renderer.render_error(f"确认论点失败: {e}")


def _parse_confirm_args(slash_cmd: str | None) -> tuple:
    """解析 /confirm 斜杠命令参数，返回 (conv_guidance, configure_dimensions)。"""
    import shlex
    conv_guidance = ""
    configure_dimensions = False
    if slash_cmd:
        try:
            parsed = shlex.split(slash_cmd[1:])
        except ValueError:
            parsed = []
        i = 0
        while i < len(parsed):
            if parsed[i] == "--guidance" and i + 1 < len(parsed):
                conv_guidance = parsed[i + 1]
                i += 2
            elif parsed[i] == "--dimensions":
                configure_dimensions = True
                i += 1
            else:
                i += 1
    return conv_guidance, configure_dimensions


async def _prompt_guidance() -> str:
    """交互式获取标准轮指导性描述。"""
    try:
        guidance_input = await asyncio.get_event_loop().run_in_executor(
            None, input, "请输入标准轮指导性描述（可选，直接回车跳过）: "
        )
        return guidance_input.strip()
    except EOFError:
        return ""


async def _maybe_configure_dimensions(
    session, configure_dimensions: bool, conv_guidance: str, slash_cmd: str | None
) -> list | None:
    """根据条件决定是否配置评分维度。"""
    from .dim_cmds import _interactive_dimension_config
    if configure_dimensions:
        return await _interactive_dimension_config(session)
    if not conv_guidance and not slash_cmd:
        try:
            dim_choice = await asyncio.get_event_loop().run_in_executor(
                None, input, "是否要配置评分维度？(y/N): "
            )
            if dim_choice.strip().lower() == "y":
                return await _interactive_dimension_config(session)
        except EOFError:
            pass
    return None


async def cmd_baseline(session: "DebugSession", args: str) -> None:
    """启动单Agent Baseline会话

    用法：
    /baseline <topic> [--desc description]

    使用 agents_div_baseline/ 和 agents_conv_baseline/ 中的单个Agent进行头脑风暴，
    作为多Agent协作的基线对照。
    """
    import shlex

    try:
        parsed = shlex.split(args)
    except ValueError:
        parsed = [args] if args else []

    topic, description = _parse_baseline_args(parsed)

    if not topic:
        topic = await _prompt_baseline_topic()
    if not topic:
        session.renderer.render_error("主题不能为空")
        return

    # 检查是否有运行中的会话
    try:
        status = await session.rest_client.get_session()
        if status.get("status") in ("running", "paused"):
            session.renderer.render_error("请先重置当前会话: /quit 后重新启动")
            return
    except Exception as e:
        logger.debug(f"获取会话状态失败: {e}")

    try:
        config = {
            "topic": topic,
            "topic_description": description,
            "baseline_mode": True,
            "debug_mode": True,
            "enable_diverge_mode": True,
            "max_div_rounds": 3,
            "max_raw_ideas": 50,
            "working_memory_window": 3,
            "conclusion_similarity_threshold": 0.85,
            "eval_traversal_order": "bottom_up",
            "agent_ids_div": [],
            "agent_ids_conv": [],
            "enable_explicit_cache": session.config.enable_explicit_cache,
        }
        result = await session.rest_client.start_session(config)
        session_id = result.get("session_id", "")
        session._session_id = session_id
        session.renderer.render_info(
            f"已启动单Agent Baseline会话 [主题: {topic}] [会话: {session_id[:8]}...]"
        )
    except Exception as e:
        session.renderer.render_error(f"启动Baseline会话失败: {e}")


def _parse_baseline_args(parsed: list) -> tuple:
    """解析 baseline 命令参数，返回 (topic, description)。"""
    topic = ""
    description = ""
    i = 0
    while i < len(parsed):
        if parsed[i] == "--desc" and i + 1 < len(parsed):
            description = parsed[i + 1]
            i += 2
        else:
            if not topic:
                topic = parsed[i]
            i += 1
    return topic, description


async def _prompt_baseline_topic() -> str:
    """交互式获取 baseline 主题。"""
    try:
        return (await asyncio.get_event_loop().run_in_executor(
            None, input, "请输入头脑风暴主题: "
        )).strip()
    except EOFError:
        return ""


