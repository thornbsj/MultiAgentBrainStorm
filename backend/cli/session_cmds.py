"""Session lifecycle commands: step + re-exports from sub-modules."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

# Re-export sub-command handlers so that commands.py import path stays unchanged
from .session_sub_cmds import (
    cmd_confirm,
    cmd_baseline,
)
from .session_convergence_cmds import cmd_convergence
from .session_snapshot_cmds import (
    cmd_save_graph,
    cmd_snapshot_save,
    cmd_snapshot_load,
    cmd_snapshot_list,
    cmd_snapshot_delete,
)

if TYPE_CHECKING:
    from .session import DebugSession

logger = logging.getLogger(__name__)

__all__ = [
    "cmd_step",
    "cmd_confirm",
    "cmd_convergence",
    "cmd_baseline",
    "cmd_save_graph",
    "cmd_snapshot_save",
    "cmd_snapshot_load",
    "cmd_snapshot_list",
    "cmd_snapshot_delete",
]


async def cmd_step(session: "DebugSession", args: str) -> None:
    """步进 n 步"""
    try:
        n = int(args.strip()) if args.strip() else 1
    except ValueError:
        n = 1

    for i in range(n):
        try:
            await session.do_step()
            if i < n - 1:
                # 等待下一个暂停事件
                await session.wait_for_pause()
        except Exception as e:
            session.renderer.render_error(f"步进失败: {e}")
            break
