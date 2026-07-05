"""斜杠命令注册与分发"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable, Awaitable, List, Tuple

from .session_cmds import (
    cmd_confirm,
    cmd_convergence,
    cmd_baseline,
    cmd_step,
    cmd_save_graph,
    cmd_snapshot_save,
    cmd_snapshot_load,
    cmd_snapshot_list,
    cmd_snapshot_delete,
)
from .agent_cmds import (
    cmd_generate_agents,
)
from .dim_cmds import (
    cmd_eval_dimensions,
    cmd_agent_dims,
    cmd_score_graph,
    cmd_gen_desc,
    cmd_gen_warm,
    cmd_gen_dims,
    cmd_auto,
)

if TYPE_CHECKING:
    from .session import DebugSession

logger = logging.getLogger(__name__)

# 命令处理器类型: async (session, args_str) -> None
CommandHandler = Callable[["DebugSession", str], Awaitable[None]]


class CommandDispatcher:
    """注册并分发斜杠命令"""

    def __init__(self):
        self._commands: dict[str, tuple[CommandHandler, str]] = {}
        self._register_defaults()

    def register(self, name: str, handler: CommandHandler, help_text: str) -> None:
        """注册一个斜杠命令"""
        self._commands[name] = (handler, help_text)

    async def dispatch(self, session: "DebugSession", raw_input: str) -> bool:
        """
        分发命令。返回 True 表示命令已处理，False 表示不是命令。
        特殊返回：如果是 /quit 返回后由 session 处理退出。
        """
        raw_input = raw_input.strip()
        if not raw_input.startswith("/"):
            return False

        parts = raw_input[1:].split(maxsplit=1)
        cmd_name = parts[0].lower()
        args_str = parts[1] if len(parts) > 1 else ""

        if cmd_name not in self._commands:
            session.renderer.render_error(f"未知命令: /{cmd_name}，输入 /help 查看帮助")
            return True

        handler, _ = self._commands[cmd_name]
        try:
            await handler(session, args_str)
        except Exception as e:
            session.renderer.render_error(f"命令执行失败: {e}")
            logger.exception(f"命令 /{cmd_name} 执行异常")

        return True

    def get_help_list(self) -> List[Tuple[str, str]]:
        """获取所有命令的帮助列表"""
        return [(f"/{name}", desc) for name, (_, desc) in sorted(self._commands.items())]

    def _register_defaults(self) -> None:
        """注册默认命令"""
        self.register("help", cmd_help, "显示所有可用命令")
        self.register("quit", cmd_quit, "退出 CLI 调试工具")
        self.register("input", cmd_input, "查看当前轮次 LLM 输入 [agent_id]")
        self.register("output", cmd_output, "查看当前轮次 LLM 输出 [agent_id]")
        self.register("graph", cmd_graph, "查看知识图谱")
        self.register("status", cmd_status, "查看会话状态")
        self.register("agents", cmd_agents, "查看 Agent 列表")
        self.register("logs", cmd_logs, "查看 LLM 调用日志 [n]")
        self.register("token", cmd_token, "查看 Token 消耗汇总")
        self.register("events", cmd_events, "查看最近事件 [type] [n]")
        self.register("topics", cmd_topics, "查看论点列表")
        self.register("config", cmd_config, "查看会话配置")
        self.register("step", cmd_step, "步进 n 步 [n]")
        self.register("confirm", cmd_confirm, "确认发散轮论点，进入标准轮")
        self.register("baseline", cmd_baseline, "启动单Agent Baseline会话 <topic>")
        self.register("convergence", cmd_convergence, "直接进入标准轮 [topic] 或 [graph_path]")
        self.register("save-graph", cmd_save_graph, "保存知识图谱到本地 [path]")
        self.register("snapshot-save", cmd_snapshot_save, "保存当前会话的完整快照 [name]")
        self.register("snapshot-load", cmd_snapshot_load, "加载快照并恢复会话 <session_id> <name>")
        self.register("snapshot-list", cmd_snapshot_list, "列出所有快照 [session_id]")
        self.register("snapshot-delete", cmd_snapshot_delete, "删除快照 <session_id> <name>")
        self.register("eval-dimensions", cmd_eval_dimensions, "管理默认评分维度配置（持久化）")
        self.register("agent-dims", cmd_agent_dims, "管理 Agent 评分维度分配")
        self.register("score-graph", cmd_score_graph, "计算知识图谱质量评分")
        self.register("generate-agents", cmd_generate_agents, "智能生成 Agent 角色及 Skill 文件")
        self.register("gen-desc", cmd_gen_desc, "自动生成主题描述 [topic]")
        self.register("gen-warm", cmd_gen_warm, "自动生成热启动思维锚点 [topic]")
        self.register("gen-dims", cmd_gen_dims, "自动生成评分维度 [topic]")
        self.register("auto", cmd_auto, "Auto 模式：自动生成全部配置并启动")


# ──── 简单命令实现（保留在主模块） ────


async def cmd_help(session: "DebugSession", args: str) -> None:
    """显示帮助"""
    session.renderer.render_help(session.commands.get_help_list())


async def cmd_quit(session: "DebugSession", args: str) -> None:
    """退出 — 实际退出逻辑由 session.run_loop 处理"""
    session._quit_requested = True


async def cmd_input(session: "DebugSession", args: str) -> None:
    """查看 LLM 输入"""
    agent_id = args.strip()
    calls = session.event_store.get_current_round_llm_calls()
    if agent_id:
        calls = [c for c in calls if agent_id.lower() in c.get("data", {}).get("caller", "").lower()]
    if not calls:
        # 回退到最近的 llm_calls
        calls = session.event_store.get_llm_calls(limit=5, agent_id=agent_id)
    session.renderer.render_llm_input(calls)


async def cmd_output(session: "DebugSession", args: str) -> None:
    """查看 LLM 输出"""
    agent_id = args.strip()
    calls = session.event_store.get_current_round_llm_calls()
    if agent_id:
        calls = [c for c in calls if agent_id.lower() in c.get("data", {}).get("caller", "").lower()]
    if not calls:
        calls = session.event_store.get_llm_calls(limit=5, agent_id=agent_id)
    session.renderer.render_llm_output(calls)


async def cmd_token(session: "DebugSession", args: str) -> None:
    """查看 Token 消耗汇总"""
    summary = session.event_store.get_token_summary()
    session.renderer.render_token_summary(summary)


async def cmd_graph(session: "DebugSession", args: str) -> None:
    """查看知识图谱"""
    try:
        graph_data = await session.rest_client.get_graph()
        session.renderer.render_graph(graph_data)
    except Exception as e:
        session.renderer.render_error(f"获取图谱失败: {e}")


async def cmd_status(session: "DebugSession", args: str) -> None:
    """查看会话状态"""
    try:
        status = await session.rest_client.get_session()
        session.renderer.render_session_status(status)
    except Exception as e:
        session.renderer.render_error(f"获取状态失败: {e}")


async def cmd_agents(session: "DebugSession", args: str) -> None:
    """查看 Agent 列表"""
    try:
        data = await session.rest_client.get_agents()
        if isinstance(data, dict) and "divergence" in data:
            session.renderer.render_agents_grouped(data)
        else:
            session.renderer.render_agents_table(data)
    except Exception as e:
        session.renderer.render_error(f"获取 Agent 列表失败: {e}")


async def cmd_logs(session: "DebugSession", args: str) -> None:
    """查看 LLM 调用日志"""
    try:
        n = int(args.strip()) if args.strip() else 5
    except ValueError:
        n = 5
    try:
        logs = await session.rest_client.get_llm_logs(limit=n)
        session.renderer.render_llm_logs(logs)
    except Exception as e:
        session.renderer.render_error(f"获取日志失败: {e}")


async def cmd_events(session: "DebugSession", args: str) -> None:
    """查看最近事件"""
    parts = args.strip().split()
    event_type = ""
    limit = 10

    if parts:
        # 第一个参数可能是类型或数字
        if parts[0].isdigit():
            limit = int(parts[0])
        else:
            event_type = parts[0]
            if len(parts) > 1 and parts[1].isdigit():
                limit = int(parts[1])

    if event_type:
        events = session.event_store.get_events_by_type(event_type, limit=limit)
    else:
        events = session.event_store.get_recent_events(limit=limit)

    session.renderer.render_events_list(events)


async def cmd_topics(session: "DebugSession", args: str) -> None:
    """查看论点列表"""
    try:
        status = await session.rest_client.get_session()
        topics = status.get("sorted_topics", [])
        session.renderer.render_topics(topics)
    except Exception as e:
        session.renderer.render_error(f"获取论点失败: {e}")


async def cmd_config(session: "DebugSession", args: str) -> None:
    """查看会话配置"""
    try:
        status = await session.rest_client.get_session()
        config = status.get("config", {})
        session.renderer.render_config(config)
    except Exception as e:
        session.renderer.render_error(f"获取配置失败: {e}")
