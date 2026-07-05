"""Auto-generation commands."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..session import DebugSession

logger = logging.getLogger(__name__)

from .dimensions import _interactive_dimension_config


async def _get_topic_for_gen(session: "DebugSession", args: str) -> str:
    """获取主题：优先使用参数，其次从当前会话配置中获取，最后交互式输入"""
    topic = args.strip()
    if topic:
        return topic
    # 尝试从当前会话获取
    try:
        status = await session.rest_client.get_session()
        config = status.get("config", {})
        topic = config.get("topic", "")
        if topic:
            return topic
    except Exception as e:
        logger.debug(f"获取会话状态失败: {e}")
    # 交互式输入
    try:
        topic = (await asyncio.get_event_loop().run_in_executor(
            None, input, "请输入头脑风暴主题: "
        )).strip()
    except EOFError:
        return ""
    return topic


async def cmd_gen_desc(session: "DebugSession", args: str) -> None:
    """自动生成主题描述

    用法：/gen-desc [topic]
    不指定 topic 时从当前会话获取或交互式输入。
    """
    topic = await _get_topic_for_gen(session, args)
    if not topic:
        session.renderer.render_error("主题不能为空")
        return

    session.renderer.render_info(f"[dim]正在为「{topic}」生成主题描述...[/dim]")
    try:
        result = await session.rest_client.generate_description(topic)
        description = result.get("description", "")
        session.renderer.render_info(f"\n[bold]=== 自动生成的主题描述 ===[/bold]\n{description}")

        # 交互式确认
        try:
            action = (await asyncio.get_event_loop().run_in_executor(
                None, input, "\n接受(Enter) / 编辑(e) / 重新生成(r): "
            )).strip().lower()
        except EOFError:
            action = ""

        if action == "e":
            edited = (await asyncio.get_event_loop().run_in_executor(
                None, input, "请输入修改后的描述: "
            )).strip()
            if edited:
                description = edited
                session.renderer.render_info("已使用编辑后的描述")
        elif action == "r":
            # 递归重试一次
            session.renderer.render_info("[dim]正在重新生成...[/dim]")
            result = await session.rest_client.generate_description(topic)
            description = result.get("description", "")
            session.renderer.render_info(f"\n[bold]=== 重新生成的主题描述 ===[/bold]\n{description}")

        session._auto_topic_description = description
        session.renderer.render_info("[green]✓ 主题描述已确认[/green]")
    except Exception as e:
        session.renderer.render_error(f"生成主题描述失败: {e}")
        session.renderer.render_info("你可以手动输入描述，或使用 /gen-desc 重试")


async def cmd_gen_warm(session: "DebugSession", args: str) -> None:
    """自动生成热启动思维锚点

    用法：/gen-warm [topic]
    """
    topic = await _get_topic_for_gen(session, args)
    if not topic:
        session.renderer.render_error("主题不能为空")
        return

    topic_description = getattr(session, '_auto_topic_description', '')
    session.renderer.render_info(f"[dim]正在为「{topic}」生成热启动思维锚点...[/dim]")
    try:
        result = await session.rest_client.generate_warm_start(topic, topic_description)
        warm_start = result.get("warm_start_anchors", "")
        session.renderer.render_info(f"\n[bold]=== 自动生成的热启动思维锚点 ===[/bold]\n{warm_start}")

        try:
            action = (await asyncio.get_event_loop().run_in_executor(
                None, input, "\n接受(Enter) / 编辑(e) / 重新生成(r): "
            )).strip().lower()
        except EOFError:
            action = ""

        if action == "e":
            edited = (await asyncio.get_event_loop().run_in_executor(
                None, input, "请输入修改后的锚点: "
            )).strip()
            if edited:
                warm_start = edited
                session.renderer.render_info("已使用编辑后的锚点")
        elif action == "r":
            session.renderer.render_info("[dim]正在重新生成...[/dim]")
            result = await session.rest_client.generate_warm_start(topic, topic_description)
            warm_start = result.get("warm_start_anchors", "")
            session.renderer.render_info(f"\n[bold]=== 重新生成的热启动思维锚点 ===[/bold]\n{warm_start}")

        session._auto_warm_start = warm_start
        session.renderer.render_info("[green]✓ 热启动锚点已确认[/green]")
    except Exception as e:
        session.renderer.render_error(f"生成热启动锚点失败: {e}")
        session.renderer.render_info("你可以手动输入锚点，或使用 /gen-warm 重试")


async def cmd_gen_dims(session: "DebugSession", args: str) -> None:
    """自动生成评分维度

    用法：/gen-dims [topic]
    """
    topic = await _get_topic_for_gen(session, args)
    if not topic:
        session.renderer.render_error("主题不能为空")
        return

    topic_description = getattr(session, '_auto_topic_description', '')
    session.renderer.render_info(f"[dim]正在为「{topic}」生成评分维度...[/dim]")
    try:
        result = await session.rest_client.generate_eval_dimensions(topic, topic_description)
        dimensions = result.get("dimensions", [])

        session.renderer.render_info("\n[bold]=== 自动生成的评分维度 ===[/bold]")
        for idx, dim in enumerate(dimensions, 1):
            session.renderer.render_info(
                f"  {idx}. [{dim['key']}] {dim['label']} "
                f"(阈值: {dim['threshold']}) - {dim['description'][:50]}..."
            )

        # 交互式确认
        try:
            action = (await asyncio.get_event_loop().run_in_executor(
                None, input, "\n接受(Enter) / 编辑(e) / 重新生成(r): "
            )).strip().lower()
        except EOFError:
            action = ""

        if action == "e":
            dimensions = await _interactive_dimension_config(session)
            if not isinstance(dimensions, list):
                dimensions = []
        elif action == "r":
            session.renderer.render_info("[dim]正在重新生成...[/dim]")
            result = await session.rest_client.generate_eval_dimensions(topic, topic_description)
            dimensions = result.get("dimensions", [])
            session.renderer.render_info("\n[bold]=== 重新生成的评分维度 ===[/bold]")
            for idx, dim in enumerate(dimensions, 1):
                session.renderer.render_info(
                    f"  {idx}. [{dim['key']}] {dim['label']} "
                    f"(阈值: {dim['threshold']}) - {dim['description'][:50]}..."
                )

        # 保存到持久化配置
        from models.session import EvalDimension
        dim_objects = [
            EvalDimension(**d) if isinstance(d, dict) else d
            for d in dimensions
        ]
        await session.rest_client.save_default_eval_dimensions(dim_objects)
        session._auto_eval_dimensions = dim_objects
        session.renderer.render_info(f"[green]✓ 已保存 {len(dim_objects)} 个评分维度[/green]")
    except Exception as e:
        session.renderer.render_error(f"生成评分维度失败: {e}")
        session.renderer.render_info("你可以使用 /eval-dimensions 手动配置，或使用 /gen-dims 重试")


async def _auto_confirm_and_start(session, topic: str, description: str, eval_dimensions, warm_start: str):
    """Step 4: 确认是否开始头脑风暴并正式启动。"""
    session.renderer.render_info("\n[bold]━━━ Step 4/4: 准备开始 ━━━[/bold]")
    session.renderer.render_info("[bold cyan]Agent 已生成完毕！[/bold cyan]")
    session.renderer.render_info("你可以在正式开始前手动添加热启动锚点（使用 /gen-warm 或在前端操作）")
    session.renderer.render_info("Auto 模式不会自动生成热启动锚点。")

    try:
        choice = (await asyncio.get_event_loop().run_in_executor(
            None, input, "\n是否现在正式开始头脑风暴？(Y/n): "
        )).strip().lower()
    except EOFError:
        choice = ""

    if choice == "n":
        session.renderer.render_info("已暂停启动。你可以：")
        session.renderer.render_info("  - 使用 /gen-warm 添加热启动锚点")
        session.renderer.render_info("  - 使用 /gen-desc 修改主题描述")
        session.renderer.render_info("  - 使用 /gen-dims 修改评分维度")
        session.renderer.render_info("  - 修改完成后再次使用 /auto 或手动启动")
        return

    try:
        status = await session.rest_client.get_session()
        if status.get("status") in ("running", "paused"):
            session.renderer.render_error("已有运行中的会话，请先重置: /quit 后重新启动")
            return
    except Exception as e:
        logger.debug(f"获取会话状态失败: {e}")

    try:
        eval_dims_data = []
        if eval_dimensions:
            eval_dims_data = [
                d.model_dump() if hasattr(d, 'model_dump') else d
                for d in eval_dimensions
            ]

        config = {
            "topic": topic,
            "topic_description": description,
            "warm_start_anchors": warm_start,
            "debug_mode": False,
            "enable_diverge_mode": True,
            "enable_explicit_cache": session.config.enable_explicit_cache,
        }
        if eval_dims_data:
            config["eval_dimensions"] = eval_dims_data

        result = await session.rest_client.start_session(config)
        session_id = result.get("session_id", "")
        session._session_id = session_id
        session.renderer.render_info(
            f"\n[bold green]✓ 头脑风暴已启动！[/bold green] "
            f"[主题: {topic}] [会话: {session_id[:8]}...]"
        )
    except Exception as e:
        session.renderer.render_error(f"启动头脑风暴失败: {e}")


async def cmd_auto(session: "DebugSession", args: str) -> None:
    """Auto 模式：自动生成全部配置并启动

    用法：/auto [topic]
    不指定 topic 时交互式输入。

    流程：
    1. 输入主题
    2. 自动生成主题描述 → 用户确认
    3. 自动生成评分标准 → 用户确认
    4. 生成 Agent → 用户确认
    5. 提示是否开始头脑风暴（告知可手动加热启动）
    6. 正式启动
    """
    import shlex
    from ..agent_cmds import cmd_generate_agents

    try:
        parsed = shlex.split(args)
    except ValueError:
        parsed = [args] if args else []

    topic = parsed[0] if parsed else ""
    if not topic:
        topic = await _get_topic_for_gen(session, "")
    if not topic:
        session.renderer.render_error("主题不能为空")
        return

    session.renderer.render_info(f"\n[bold cyan]═══ Auto 模式启动 ═══[/bold cyan]")
    session.renderer.render_info(f"[bold]主题[/bold]: {topic}")
    session.renderer.render_info("")

    session._auto_topic_description = ""
    session._auto_warm_start = ""
    session._auto_eval_dimensions = None

    # Step 1: 自动生成主题描述
    session.renderer.render_info("[bold]━━━ Step 1/4: 生成主题描述 ━━━[/bold]")
    await cmd_gen_desc(session, topic)
    description = getattr(session, '_auto_topic_description', '')

    # Step 2: 自动生成评分维度
    session.renderer.render_info("\n[bold]━━━ Step 2/4: 生成评分维度 ━━━[/bold]")
    await cmd_gen_dims(session, topic)
    eval_dimensions = getattr(session, '_auto_eval_dimensions', None)

    # Step 3: 生成 Agent
    session.renderer.render_info("\n[bold]━━━ Step 3/4: 生成 Agent ━━━[/bold]")
    await cmd_generate_agents(session, f'--topic "{topic}" --desc "{description}" --phase both')

    # Step 4: 确认并启动
    warm_start = getattr(session, '_auto_warm_start', '')
    await _auto_confirm_and_start(session, topic, description, eval_dimensions, warm_start)
