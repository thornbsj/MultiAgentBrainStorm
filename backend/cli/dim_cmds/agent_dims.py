"""Agent dimension assignment commands."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..session import DebugSession

logger = logging.getLogger(__name__)


async def _async_input(prompt: str) -> str:
    """异步获取用户输入。"""
    return (await asyncio.get_event_loop().run_in_executor(
        None, input, prompt
    )).strip()


async def _select_agent_index(session, conv_agents: list, prompt: str) -> int | None:
    """交互式选择 Agent，返回索引（0-based）或 None。"""
    for idx, agent in enumerate(conv_agents, 1):
        name = agent.get("name", agent.get("id", "?"))
        keys = agent.get("eval_dimension_keys", []) or []
        hint = f" [{', '.join(keys)}]" if keys else " [全部]"
        session.renderer.render_info(f"  {idx}. {name}{hint}")

    try:
        n = len(conv_agents)
        idx = int(await _async_input(f"  {prompt} [1-{n}]: ")) - 1
        if 0 <= idx < n:
            return idx
        session.renderer.render_error(f"无效的编号，请输入 1-{n} 范围内的数字")
    except ValueError:
        session.renderer.render_error("请输入有效数字")
    return None


async def _configure_agent_dims(session, agent: dict, dimensions: list, idx: int, conv_agents: list) -> None:
    """为指定 Agent 配置评分维度子集。"""
    agent_id = agent.get("id", "")
    agent_name = agent.get("name", agent_id)
    current_keys = agent.get("eval_dimension_keys", []) or []

    session.renderer.render_info(f"\n为 [bold]{agent_name}[/bold] 选择评分维度（空格分隔编号，回车=全部维度）:")
    for d_idx, dim in enumerate(dimensions, 1):
        key = dim.get("key", "")
        label = dim.get("label", key)
        marker = " *" if key in current_keys else ""
        session.renderer.render_info(f"  {d_idx}. [{key}] {label}{marker}")

    try:
        sel_str = (await _async_input("  选择维度编号（空格分隔，回车=全部）: ")).strip()
    except EOFError:
        return

    if not sel_str:
        new_keys = []
    else:
        try:
            sel_indices = [int(x) - 1 for x in sel_str.split()]
            new_keys = []
            for si in sel_indices:
                if 0 <= si < len(dimensions):
                    new_keys.append(dimensions[si].get("key", ""))
                else:
                    session.renderer.render_error(f"  跳过无效编号: {si + 1}")
        except ValueError:
            session.renderer.render_error("请输入有效的数字序列")
            return

    try:
        result = await session.rest_client.update_agent(
            agent_id, {"eval_dimension_keys": new_keys}
        )
        conv_agents[idx] = result
        keys_display = ", ".join(new_keys) if new_keys else "全部维度"
        session.renderer.render_info(f"  已保存: {agent_name} → [{keys_display}]")
    except Exception as e:
        session.renderer.render_error(f"保存失败: {e}")


async def _clear_agent_dims(session, agent: dict, idx: int, conv_agents: list) -> None:
    """清空指定 Agent 的维度分配。"""
    agent_id = agent.get("id", "")
    agent_name = agent.get("name", agent_id)
    try:
        result = await session.rest_client.update_agent(
            agent_id, {"eval_dimension_keys": []}
        )
        conv_agents[idx] = result
        session.renderer.render_info(f"  已清空: {agent_name} → 全部维度（默认）")
    except Exception as e:
        session.renderer.render_error(f"清空失败: {e}")


async def cmd_agent_dims(session: "DebugSession", args: str) -> None:
    """管理 Agent 评分维度分配

    用法：
    /agent-dims

    进入交互式界面，为每个标准轮 Agent 配置其负责评分的维度子集。
    空配置 = 全部维度（向后兼容）。
    """
    # 1. 获取标准轮 Agent 列表
    try:
        agents_data = await session.rest_client.get_agents()
        conv_agents = agents_data.get("convergence", []) if isinstance(agents_data, dict) else []
    except Exception as e:
        session.renderer.render_error(f"获取 Agent 列表失败: {e}")
        return

    if not conv_agents:
        session.renderer.render_error("没有标准轮 Agent")
        return

    # 2. 获取可用维度
    dimensions = []
    try:
        status = await session.rest_client.get_session()
        config = status.get("config", {})
        dims_data = config.get("eval_dimensions", [])
        if dims_data:
            dimensions = dims_data if isinstance(dims_data[0], dict) else [d.__dict__ for d in dims_data]
    except Exception as e:
        logger.debug(f"获取会话状态失败: {e}")

    if not dimensions:
        try:
            dims_data = await session.rest_client.get_default_eval_dimensions()
            if dims_data:
                dimensions = dims_data if isinstance(dims_data[0], dict) else [d.__dict__ for d in dims_data]
        except Exception as e:
            logger.debug(f"获取会话状态失败: {e}")

    if not dimensions:
        session.renderer.render_error("无法获取评分维度，请先配置评分维度 (/eval-dimensions)")
        return

    # 3. 显示当前分配情况
    session.renderer.render_info("\n[bold]=== Agent 评分维度分配 ===[/bold]")
    session.renderer.render_info("空配置 = 负责全部维度（默认行为）")
    session.renderer.render_agent_dimensions(conv_agents, dimensions)

    # 4. 交互式编辑循环
    while True:
        session.renderer.render_info("\n操作: 配置Agent维度(c) 清空Agent维度(r) 完成(done)")
        try:
            action = (await _async_input("请选择操作: ")).lower()
        except EOFError:
            break

        if action == "done" or action == "":
            break
        elif action == "c":
            session.renderer.render_info("\n标准轮 Agent 列表:")
            idx = await _select_agent_index(session, conv_agents, "选择 Agent 编号")
            if idx is not None:
                await _configure_agent_dims(session, conv_agents[idx], dimensions, idx, conv_agents)
        elif action == "r":
            session.renderer.render_info("\n标准轮 Agent 列表:")
            idx = await _select_agent_index(session, conv_agents, "要清空的 Agent 编号")
            if idx is not None:
                await _clear_agent_dims(session, conv_agents[idx], idx, conv_agents)
        else:
            session.renderer.render_info("未知操作，请重新选择")

    # 5. 显示最终结果
    session.renderer.render_info("\n[bold]最终 Agent 维度分配:[/bold]")
    session.renderer.render_agent_dimensions(conv_agents, dimensions)
