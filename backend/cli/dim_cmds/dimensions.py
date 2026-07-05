"""Dimension CRUD commands."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..session import DebugSession

logger = logging.getLogger(__name__)


# ── 通用维度编辑辅助函数 ──────────────────────────────────────────────

async def _async_input(prompt: str) -> str:
    """异步获取用户输入。"""
    return (await asyncio.get_event_loop().run_in_executor(
        None, input, prompt
    )).strip()


def _display_dimensions(renderer, dimensions: list) -> None:
    """显示维度列表。"""
    if dimensions:
        renderer.render_info("\n当前维度列表:")
        for idx, dim in enumerate(dimensions, 1):
            renderer.render_info(
                f"  {idx}. [{dim['key']}] {dim['label']} "
                f"(阈值: {dim['threshold']}) - {dim['description'][:50]}..."
            )
    else:
        renderer.render_info("\n（暂无维度，请添加）")


async def _add_dimension(session, dimensions: list) -> None:
    """交互式添加维度。"""
    try:
        key = await _async_input("  维度key (英文，如 'creativity'): ")
        label = await _async_input("  维度标签 (中文，如 '创造性'): ")
        desc = await _async_input("  维度说明 (1-5分说明): ")
        thresh_str = await _async_input("  最低阈值 (1.0-5.0, 默认 2.0): ")
        threshold = float(thresh_str) if thresh_str else 2.0
        if not key or not label:
            session.renderer.render_error("key和标签不能为空")
            return
        dimensions.append({"key": key, "label": label, "description": desc, "threshold": threshold})
        session.renderer.render_info(f"  已添加维度: [{key}] {label}")
    except ValueError:
        session.renderer.render_error("阈值必须是数字")


async def _delete_dimension(session, dimensions: list) -> None:
    """交互式删除维度。"""
    try:
        n = len(dimensions)
        idx = int(await _async_input(f"  要删除的维度编号 [1-{n}]: ")) - 1
        if 0 <= idx < n:
            removed = dimensions.pop(idx)
            session.renderer.render_info(f"  已删除: [{removed['key']}] {removed['label']}")
        else:
            session.renderer.render_error(f"无效的编号，请输入 1-{n} 范围内的数字")
    except ValueError:
        session.renderer.render_error("请输入有效数字")


async def _edit_dimension(session, dimensions: list) -> None:
    """交互式编辑维度。"""
    try:
        n = len(dimensions)
        idx = int(await _async_input(f"  要编辑的维度编号 [1-{n}]: ")) - 1
        if 0 <= idx < n:
            dim = dimensions[idx]
            session.renderer.render_info(f"  编辑 [{dim['key']}] {dim['label']}:")
            new_key = await _async_input(f"    key (当前: {dim['key']}): ")
            new_label = await _async_input(f"    标签 (当前: {dim['label']}): ")
            new_desc = await _async_input(f"    说明 (当前: {dim['description'][:30]}...): ")
            new_thresh_str = await _async_input(f"    阈值 (当前: {dim['threshold']}): ")
            if new_key: dim['key'] = new_key
            if new_label: dim['label'] = new_label
            if new_desc: dim['description'] = new_desc
            if new_thresh_str: dim['threshold'] = float(new_thresh_str)
            session.renderer.render_info("  已更新")
        else:
            session.renderer.render_error(f"无效的编号，请输入 1-{n} 范围内的数字")
    except ValueError:
        session.renderer.render_error("请输入有效数字")


async def _dimension_edit_loop(session, dimensions: list, show_title: str = "评分维度配置") -> None:
    """通用维度编辑循环。"""
    while True:
        session.renderer.render_info("")
        session.renderer.render_info(f"[bold]=== {show_title} ===[/bold]")
        _display_dimensions(session.renderer, dimensions)
        session.renderer.render_info("\n操作: 添加维度(a) 删除维度(d) 编辑维度(e) 完成(done)")
        try:
            action = (await _async_input("请选择操作: ")).lower()
        except EOFError:
            break

        if action == "done" or action == "":
            if not dimensions:
                session.renderer.render_error("至少需要一个维度")
                continue
            break
        elif action == "a":
            await _add_dimension(session, dimensions)
        elif action == "d":
            await _delete_dimension(session, dimensions)
        elif action == "e":
            await _edit_dimension(session, dimensions)
        else:
            session.renderer.render_info("未知操作，请重新选择")


# ── 公共命令 ─────────────────────────────────────────────────────────

async def _interactive_dimension_config(session: "DebugSession") -> list:
    """交互式配置评分维度"""
    from models.session import EvalDimension

    # 先获取当前配置作为默认值
    current_dims = []
    try:
        status = await session.rest_client.get_session()
        config = status.get("config", {})
        dims_data = config.get("eval_dimensions", [])
        if dims_data:
            current_dims = [EvalDimension(**d) if isinstance(d, dict) else d for d in dims_data]
    except Exception as e:
        logger.debug(f"获取会话状态失败: {e}")

    # 如果没有当前配置，从持久化默认配置加载
    if not current_dims:
        try:
            dims_data = await session.rest_client.get_default_eval_dimensions()
            if dims_data:
                current_dims = [EvalDimension(**d) if isinstance(d, dict) else d for d in dims_data]
        except Exception as e:
            logger.debug(f"获取会话状态失败: {e}")
        if not current_dims:
            from models.session import _default_eval_dimensions
            current_dims = _default_eval_dimensions()

    dimensions = [
        {"key": d.key, "label": d.label, "description": d.description, "threshold": d.threshold}
        for d in current_dims
    ]

    await _dimension_edit_loop(session, dimensions, show_title="评分维度配置")
    return [EvalDimension(**d) for d in dimensions]


async def _handle_eval_dimensions_reset(session) -> None:
    """处理 --reset 操作：重置维度为硬编码默认值。"""
    try:
        result = await session.rest_client.reset_default_eval_dimensions()
        dims = result.get("dimensions", [])
        session.renderer.render_info(result.get("message", "已重置"))
        session.renderer.render_config({"eval_dimensions": dims})
    except Exception as e:
        session.renderer.render_error(f"重置维度失败: {e}")


async def _fetch_default_dimensions(session) -> list:
    """获取当前默认维度配置，返回字典列表。"""
    try:
        current_dims = await session.rest_client.get_default_eval_dimensions()
    except Exception as e:
        session.renderer.render_error(f"获取维度配置失败: {e}")
        return None
    return [
        d if isinstance(d, dict) else {
            "key": d.key, "label": d.label,
            "description": d.description, "threshold": d.threshold,
        }
        for d in current_dims
    ]


async def _eval_dimensions_edit_loop_with_reset(session, dimensions: list) -> None:
    """交互式编辑维度循环（带重置功能）。"""
    while True:
        session.renderer.render_info("")
        session.renderer.render_info("[bold]=== 默认评分维度配置 ===[/bold]")
        session.renderer.render_info("此配置将持久化保存，作为新会话的默认维度")
        _display_dimensions(session.renderer, dimensions)
        session.renderer.render_info("\n操作: 添加维度(a) 删除维度(d) 编辑维度(e) 重置默认(r) 完成(done)")
        try:
            action = (await _async_input("请选择操作: ")).lower()
        except EOFError:
            break

        if action == "done" or action == "":
            if not dimensions:
                session.renderer.render_error("至少需要一个维度")
                continue
            break
        elif action == "a":
            await _add_dimension(session, dimensions)
        elif action == "d":
            await _delete_dimension(session, dimensions)
        elif action == "e":
            await _edit_dimension(session, dimensions)
        elif action == "r":
            await _handle_reset_in_loop(session, dimensions)
        else:
            session.renderer.render_info("未知操作，请重新选择")


async def _handle_reset_in_loop(session, dimensions: list) -> None:
    """处理编辑循环中的重置操作。"""
    try:
        confirm = (await _async_input("  确认重置为硬编码默认值？(y/N): ")).lower()
        if confirm == "y":
            result = await session.rest_client.reset_default_eval_dimensions()
            dims = result.get("dimensions", [])
            dimensions[:] = [
                d if isinstance(d, dict) else {
                    "key": d.key, "label": d.label,
                    "description": d.description, "threshold": d.threshold,
                }
                for d in dims
            ]
            session.renderer.render_info(result.get("message", "已重置"))
        else:
            session.renderer.render_info("  已取消重置")
    except Exception as e:
        session.renderer.render_error(f"重置维度失败: {e}")


async def _save_eval_dimensions(session, dimensions: list) -> None:
    """保存维度配置并持久化。"""
    from models.session import EvalDimension
    dim_objects = [EvalDimension(**d) for d in dimensions]
    result = await session.rest_client.save_default_eval_dimensions(dim_objects)
    session.renderer.render_info(result.get("message", "已保存维度配置"))
    session.renderer.render_config({"eval_dimensions": result.get("dimensions", [])})


async def cmd_eval_dimensions(session: "DebugSession", args: str) -> None:
    """管理默认评分维度配置（持久化到文件）

    用法：
    /eval-dimensions

    进入交互式界面，可添加、删除、编辑维度，完成后持久化保存。
    输入 /eval-dimensions --reset 可直接重置为硬编码默认值。
    """
    if args.strip() == "--reset":
        await _handle_eval_dimensions_reset(session)
        return

    dimensions = await _fetch_default_dimensions(session)
    if dimensions is None:
        return

    await _eval_dimensions_edit_loop_with_reset(session, dimensions)

    try:
        await _save_eval_dimensions(session, dimensions)
    except Exception as e:
        session.renderer.render_error(f"保存维度配置失败: {e}")

