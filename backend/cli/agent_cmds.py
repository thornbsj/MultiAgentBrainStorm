"""Agent management commands: generate-agents and helpers."""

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


async def _edit_candidates(session: "DebugSession", candidates: list, phase_label: str) -> list:
    """交互式编辑候选角色列表：勾选/编辑/删除/添加"""
    selected = [True] * len(candidates)

    while True:
        session.renderer.render_info(f"\n[bold]=== {phase_label}候选角色 ===[/bold]")
        for idx, c in enumerate(candidates, 1):
            mark = "[green]✓[/green]" if selected[idx - 1] else "[dim]✗[/dim]"
            session.renderer.render_info(
                f"  {idx}. {mark} [bold]{c['name']}[/bold] — {c['summary']}"
            )
        session.renderer.render_info(
            "\n操作: 勾选/取消(t) 编辑名称(n) 编辑简介(s) 添加(a) 删除(d) 确认(done)"
        )
        try:
            action = (await _async_input("请选择操作: ")).lower()
        except EOFError:
            break

        if action == "done" or action == "":
            break
        elif action in ("t", "n", "s", "d"):
            try:
                idx = int(await _async_input(f"  候选编号 [1-{len(candidates)}]: ")) - 1
                if not (0 <= idx < len(candidates)):
                    session.renderer.render_error("请输入有效数字")
                    continue
            except ValueError:
                session.renderer.render_error("请输入有效数字")
                continue

            if action == "t":
                selected[idx] = not selected[idx]
                state = "已勾选" if selected[idx] else "已取消"
                session.renderer.render_info(f"  {state}: {candidates[idx]['name']}")
            elif action == "n":
                new_name = await _async_input(f"  新名称 (当前: {candidates[idx]['name']}): ")
                if new_name:
                    candidates[idx]["name"] = new_name
                    session.renderer.render_info("  已更新")
            elif action == "s":
                new_summary = await _async_input(f"  新简介 (当前: {candidates[idx]['summary'][:40]}...): ")
                if new_summary:
                    candidates[idx]["summary"] = new_summary
                    session.renderer.render_info("  已更新")
            elif action == "d":
                removed = candidates.pop(idx)
                selected.pop(idx)
                session.renderer.render_info(f"  已删除: {removed['name']}")
        elif action == "a":
            try:
                new_name = (await _async_input("  新角色名称: ")).strip()
                new_summary = (await _async_input("  新角色简介: ")).strip()
                if new_name and new_summary:
                    candidates.append({"name": new_name, "summary": new_summary})
                    selected.append(True)
                    session.renderer.render_info(f"  已添加: {new_name}")
                else:
                    session.renderer.render_error("  名称和简介均不能为空")
            except EOFError:
                pass
        else:
            session.renderer.render_info("未知操作，请重新选择")

    return [c for c, s in zip(candidates, selected) if s]


async def _parse_gen_agent_args(args: str):
    """解析 generate-agents 参数，返回 (topic, description, phase)。"""
    import shlex
    try:
        parsed = shlex.split(args)
    except ValueError:
        parsed = [args] if args else []

    topic = ""
    description = ""
    phase = "both"

    i = 0
    while i < len(parsed):
        if parsed[i] == "--topic" and i + 1 < len(parsed):
            topic = parsed[i + 1]
            i += 2
        elif parsed[i] == "--desc" and i + 1 < len(parsed):
            description = parsed[i + 1]
            i += 2
        elif parsed[i] == "--phase" and i + 1 < len(parsed):
            phase = parsed[i + 1]
            i += 2
        else:
            if not topic:
                topic = parsed[i]
            i += 1
    return topic, description, phase


async def _get_topic_and_description(session, topic: str, description: str) -> tuple:
    """交互式获取主题和描述。"""
    if not topic:
        try:
            topic = await _async_input("请输入头脑风暴主题: ")
        except EOFError:
            return "", description
        if not topic:
            session.renderer.render_error("主题不能为空")
            return "", description

    if not description:
        try:
            description = await _async_input("请输入主题详细描述（可选，回车跳过）: ")
        except EOFError:
            pass
    return topic, description


async def _fetch_candidates(session, topic: str, description: str, phase: str) -> tuple:
    """获取发散轮和标准轮的候选角色，返回 (div_candidates, conv_candidates)。"""
    div_candidates, conv_candidates = [], []
    try:
        if phase in ("div", "both"):
            session.renderer.render_info("\n[dim]正在推荐发散轮候选角色...[/dim]")
            res = await session.rest_client.generate_candidates(
                topic=topic, description=description, phase="div"
            )
            div_candidates = res.get("candidates", [])
        if phase in ("conv", "both"):
            session.renderer.render_info("[dim]正在推荐标准轮候选角色...[/dim]")
            res = await session.rest_client.generate_candidates(
                topic=topic, description=description, phase="conv"
            )
            conv_candidates = res.get("candidates", [])
    except Exception as e:
        session.renderer.render_error(f"角色推荐失败: {e}")
        return None, None
    return div_candidates, conv_candidates


async def _confirm_agent_generation(session, div_candidates, conv_candidates) -> bool:
    """确认是否生成 Agent，返回 True 表示用户确认。"""
    total = len(div_candidates) + len(conv_candidates)
    if total == 0:
        session.renderer.render_error("没有选中任何角色，已取消")
        return False

    session.renderer.render_info(
        f"\n将生成 [bold]{len(div_candidates)}[/bold] 个发散轮 + "
        f"[bold]{len(conv_candidates)}[/bold] 个标准轮 Agent"
    )
    session.renderer.render_info("[yellow]注意[/yellow]: 旧 config 会自动备份到 data/agent_backups/")

    try:
        confirm = (await _async_input("确认生成？(y/N): ")).lower()
    except EOFError:
        confirm = ""
    if confirm != "y":
        session.renderer.render_info("已取消")
        return False
    return True


async def _generate_skills(session, div_candidates, conv_candidates, topic, description) -> None:
    """生成 Agent Skill 文件。"""
    try:
        if div_candidates:
            session.renderer.render_info("\n[dim]正在生成发散轮 Skill（可能需 1~2 分钟）...[/dim]")
            result = await session.rest_client.generate_skills(
                agents=div_candidates, topic=topic, description=description, phase="div"
            )
            session.renderer.render_agent_generation_result(result)
        if conv_candidates:
            session.renderer.render_info("\n[dim]正在生成标准轮 Skill（可能需 1~2 分钟）...[/dim]")
            result = await session.rest_client.generate_skills(
                agents=conv_candidates, topic=topic, description=description, phase="conv"
            )
            session.renderer.render_agent_generation_result(result)
    except Exception as e:
        session.renderer.render_error(f"Skill 生成失败: {e}")
        return

    session.renderer.render_info(
        "\n[bold green]✓ Agent 生成完成！[/bold green] "
        "使用 /agents 查看新列表，或在前端刷新。"
    )


async def cmd_generate_agents(session: "DebugSession", args: str) -> None:
    """智能生成 Agent 角色及 Skill 文件

    用法：
    /generate-agents --topic "主题" [--desc "描述"] [--phase div|conv|both]
    不带参数时进入交互式流程。
    """
    topic, description, phase = await _parse_gen_agent_args(args)

    if phase not in ("div", "conv", "both"):
        session.renderer.render_error("phase 必须是 div/conv/both")
        return

    topic, description = await _get_topic_and_description(session, topic, description)
    if not topic:
        return

    session.renderer.render_info(f"\n[bold]主题[/bold]: {topic}")
    if description:
        session.renderer.render_info(f"[bold]描述[/bold]: {description[:80]}...")

    # 推荐候选
    div_candidates, conv_candidates = await _fetch_candidates(
        session, topic, description, phase
    )
    if div_candidates is None:
        return

    session.renderer.render_agent_candidates(div_candidates, conv_candidates)

    # 交互编辑
    if phase in ("div", "both") and div_candidates:
        div_candidates = await _edit_candidates(session, div_candidates, "发散轮")
    if phase in ("conv", "both") and conv_candidates:
        conv_candidates = await _edit_candidates(session, conv_candidates, "标准轮")

    # 确认
    if not await _confirm_agent_generation(session, div_candidates, conv_candidates):
        return

    # 生成 Skill
    await _generate_skills(session, div_candidates, conv_candidates, topic, description)
