"""终端 UI 渲染器（基于 rich）"""

import json
from typing import List, Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.tree import Tree
from rich.text import Text
from rich.rule import Rule


class Renderer:
    """使用 rich 库进行终端 UI 渲染"""

    def __init__(self, no_color: bool = False):
        self.console = Console(no_color=no_color)

    def render_welcome(self) -> None:
        """渲染欢迎信息"""
        self.console.print(
            Panel(
                "[bold cyan]AIBrainStorm CLI 调试工具[/bold cyan]\n\n"
                "输入 [bold]/help[/bold] 查看可用命令\n"
                "按 [bold]Enter[/bold] 推进到下一步\n"
                "输入 [bold]/quit[/bold] 退出",
                title="🧠 Debug Mode",
                border_style="bright_blue",
            )
        )

    def render_connected(self, base_url: str) -> None:
        """渲染连接成功"""
        self.console.print(f"[green]✓[/green] 已连接到后端 {base_url}")

    def render_session_started(self, session_id: str, topic: str) -> None:
        """渲染会话启动"""
        self.console.print(
            f"[green]✓[/green] 会话已启动 [dim]{session_id[:8]}...[/dim]\n"
            f"  主题: [bold]{topic}[/bold]\n"
            f"  模式: [yellow]调试模式[/yellow]（每步暂停）"
        )

    def render_event(self, event: dict) -> None:
        """渲染 WebSocket 事件"""
        event_type = event.get("type", "unknown")
        data = event.get("data", {})

        handler = getattr(self, f"_render_{event_type}", None)
        if handler:
            handler(data)
        # llm_call 静默存储，不直接显示

    def _render_agent_action(self, data: dict) -> None:
        from config import parse_thinking_answer
        
        agent_id = data.get("agent_id", "Unknown")
        agent_name = data.get("agent_name", agent_id)
        action_type = data.get("action_type", "speak")
        content = data.get("content", "")
        thinking = data.get("thinking", "")  # 新增 thinking 字段

        if action_type == "speak":
            icon = "💬"
            style = "cyan"
        elif action_type == "think":
            icon = "💭"
            style = "dim"
        elif action_type == "vote":
            icon = "🗳️"
            style = "yellow"
        else:
            icon = "▶"
            style = "white"

        self.console.print(
            f"\n{icon} [bold green]{agent_name}[/bold green] ([dim]{agent_id}[/dim]):"
        )
        
        # 如果有 thinking 部分，先展示
        if thinking:
            self.console.print(
                Panel(
                    thinking[:300] + ("..." if len(thinking) > 300 else ""),
                    title="💭 思考过程",
                    border_style="bright_black",
                    style="dim italic",
                )
            )
        
        # 展示 answer 部分
        self.console.print(f"   [{style}]{content}[/{style}]")

    def _render_phase_change(self, data: dict) -> None:
        phase = data.get("phase", "")
        phase_names = {
            "divergence": "发散轮 Divergence",
            "convergence": "标准轮 Convergence",
            "done": "完成",
        }
        name = phase_names.get(phase, phase)
        self.console.print(Rule(f"[bold magenta]阶段切换 → {name}[/bold magenta]", style="magenta"))

    def _render_round_start(self, data: dict) -> None:
        round_num = data.get("round", data.get("div_round", ""))
        self.console.print(Rule(f"[yellow]轮次 {round_num} 开始[/yellow]", style="yellow"))

    def _render_macro_round_start(self, data: dict) -> None:
        macro_index = data.get("macro_index", 0)
        topic = data.get("topic", "")
        label = topic.get("label", str(topic)) if isinstance(topic, dict) else str(topic)
        self.console.print(
            f"\n[bold yellow]━━━ 大回合 #{macro_index + 1} ━━━[/bold yellow]\n"
            f"  讨论论点: [bold]{label}[/bold]"
        )

    def _render_micro_round_start(self, data: dict) -> None:
        micro_round = data.get("micro_round", 0)
        self.console.print(f"  [dim]── 小回合 {micro_round} ──[/dim]")

    def _render_host_decision(self, data: dict) -> None:
        action = data.get("action", "")
        reason = data.get("reason", "")
        color = "green" if action == "continue" else "red"
        self.console.print(
            Panel(
                f"决策: [bold {color}]{action.upper()}[/bold {color}]\n"
                f"原因: {reason}",
                title="🤖 AI 主持人",
                border_style="magenta",
            )
        )

    def _render_vote_result(self, data: dict) -> None:
        topic_id = data.get("topic_id", "")
        votes = data.get("votes_summary", {})
        self.console.print(
            Panel(
                f"论点: {topic_id}\n投票结果: {json.dumps(votes, ensure_ascii=False)}",
                title="🗳️ 投票结果",
                border_style="yellow",
            )
        )

    def _render_node_created(self, data: dict) -> None:
        label = data.get("label", "")
        created_by = data.get("created_by", "")
        node_type = data.get("node_type", "")
        self.console.print(
            f"  [bright_blue]📌 新节点[/bright_blue]: [{node_type}] {label} (by {created_by})"
        )

    def _render_host_extracting(self, data: dict) -> None:
        message = data.get("message", "主持人正在提炼观点...")
        self.console.print(f"  [dim]⏳ {message}[/dim]")

    def _render_host_extract_done(self, data: dict) -> None:
        node_count = data.get("node_count", 0)
        self.console.print(f"  [green]✓ 提炼完成，新增 {node_count} 个节点[/green]")

    def _render_topics_review(self, data: dict) -> None:
        topics = data.get("topics", [])
        message = data.get("message", "")
        self.console.print(f"\n[yellow]{message}[/yellow]")
        for i, t in enumerate(topics, 1):
            label = t.get("label", str(t)) if isinstance(t, dict) else str(t)
            self.console.print(f"  {i}. {label}")

    def _render_session_complete(self, data: dict) -> None:
        self.console.print(Rule("[bold green]会话完成[/bold green]", style="green"))
        verdicts = data.get("final_verdicts", [])
        if verdicts:
            for v in verdicts:
                self.console.print(f"  • {v}")

    def _render_session_done(self, data: dict) -> None:
        self.console.print("\n[bold green]✓ 会话已结束[/bold green]")

    def _render_skills_ready(self, data: dict) -> None:
        self.console.print("[green]✓ Agent 技能加载完毕[/green]")

    def _render_error(self, data: dict) -> None:
        message = data.get("message", data.get("error", str(data)))
        self.console.print(f"[bold red]✗ 错误: {message}[/bold red]")

    def _render_connected(self, data: dict) -> None:
        pass  # 忽略 WS connected 事件，由 render_connected 处理

    # ──── 命令输出渲染 ────

    def render_debug_pause(self, label: str, phase: str) -> None:
        """渲染调试暂停提示"""
        self.console.print(
            f"\n[bold yellow on dark_orange3]"
            f" ⏸  暂停 [/bold yellow on dark_orange3]"
            f" 节点 [bold]{label}[/bold] 执行完毕 (phase: {phase})"
        )
        self.console.print(
            "[dim]   按 Enter 继续下一步，或输入 /命令 查询信息[/dim]"
        )

    def render_llm_input(self, records: List[dict]) -> None:
        """渲染 LLM 输入 messages"""
        if not records:
            self.console.print("[dim]当前轮次暂无 LLM 调用记录[/dim]")
            return

        for record in records:
            data = record.get("data", record)
            caller = data.get("caller", "unknown")
            messages = data.get("messages_summary", [])

            content_lines = []
            for msg in messages:
                role = msg.get("role", "?")
                text = msg.get("content", "")
                if len(text) > 500:
                    text = text[:500] + "..."
                content_lines.append(f"[bold]{role}[/bold]: {text}")

            self.console.print(
                Panel(
                    "\n\n".join(content_lines) if content_lines else "[dim]无 messages[/dim]",
                    title=f"LLM Input [{caller}]",
                    border_style="blue",
                )
            )

    def render_llm_output(self, records: List[dict]) -> None:
        """渲染 LLM 输出"""
        if not records:
            self.console.print("[dim]当前轮次暂无 LLM 调用记录[/dim]")
            return

        for record in records:
            data = record.get("data", record)
            caller = data.get("caller", "unknown")
            response = data.get("response", "")
            elapsed = data.get("elapsed_ms", 0)
            tokens = data.get("token_usage", {})
            model = data.get("model", "")

            meta_line = f"模型: {model} | 耗时: {elapsed}ms"
            if tokens:
                meta_line += f" | Tokens: {json.dumps(tokens)}"

            self.console.print(
                Panel(
                    f"[dim]{meta_line}[/dim]\n\n{response}",
                    title=f"LLM Output [{caller}]",
                    border_style="green",
                )
            )

    def render_graph(self, graph_data: dict) -> None:
        """渲染知识图谱"""
        nodes = graph_data.get("nodes", [])
        edges = graph_data.get("edges", [])

        if not nodes:
            self.console.print("[dim]知识图谱为空[/dim]")
            return

        tree = Tree("[bold bright_blue]知识图谱[/bold bright_blue]")

        # 构建父子关系
        children_map: dict = {}
        for edge in edges:
            source = edge.get("source", "")
            target = edge.get("target", "")
            children_map.setdefault(source, []).append(target)

        # 找根节点
        node_map = {n.get("id", ""): n for n in nodes}
        child_ids = {target for targets in children_map.values() for target in targets}
        root_ids = [n.get("id", "") for n in nodes if n.get("id", "") not in child_ids]

        def add_subtree(parent_tree, node_id: str, depth: int = 0):
            if depth > 5:
                return
            node = node_map.get(node_id, {})
            label = node.get("label", node_id)
            node_type = node.get("type", "")
            created_by = node.get("created_by", "")
            suffix = f" (by: {created_by})" if created_by else ""
            branch = parent_tree.add(f"[{node_type}] {label}{suffix}")
            for child_id in children_map.get(node_id, []):
                add_subtree(branch, child_id, depth + 1)

        for rid in root_ids:
            add_subtree(tree, rid)

        self.console.print(tree)
        self.console.print(f"\n[dim]节点总数: {len(nodes)} | 边总数: {len(edges)}[/dim]")

    def render_session_status(self, status: dict) -> None:
        """渲染会话状态"""
        table = Table(title="会话状态", show_header=False, border_style="blue")
        table.add_column("Key", style="bold")
        table.add_column("Value")

        table.add_row("Session ID", status.get("session_id", "-")[:16] + "...")
        table.add_row("Status", status.get("status", "-"))
        table.add_row("Phase", status.get("phase", "-"))
        table.add_row("Macro Index", str(status.get("current_macro_index", "-")))
        table.add_row("Micro Round", str(status.get("current_micro_round", "-")))

        topics = status.get("sorted_topics", [])
        table.add_row("Topics Count", str(len(topics)))

        config = status.get("config", {})
        if config:
            table.add_row("Topic", config.get("topic", "-"))
            table.add_row("Debug Mode", str(config.get("debug_mode", False)))

        self.console.print(table)

    def render_agents_table(self, agents: list) -> None:
        """渲染 Agent 列表"""
        table = Table(title="Agent 列表", border_style="green")
        table.add_column("ID", style="bold")
        table.add_column("名称")
        table.add_column("性格", max_width=40)
        table.add_column("Temperature")

        for agent in agents:
            llm_config = agent.get("llm_config", {})
            table.add_row(
                agent.get("id", ""),
                agent.get("name", ""),
                (agent.get("personality", "")[:40] + "..." if len(agent.get("personality", "")) > 40 else agent.get("personality", "")),
                str(llm_config.get("temperature", "-")),
            )

        self.console.print(table)

    def render_agents_grouped(self, data: dict) -> None:
        """渲染分组 Agent 列表（发散轮 + 标准轮）"""
        for group_key, group_label in [("divergence", "发散轮 Agent"), ("convergence", "标准轮 Agent")]:
            agents = data.get(group_key, [])
            table = Table(title=group_label, border_style="green")
            table.add_column("ID", style="bold")
            table.add_column("名称")
            table.add_column("性格", max_width=40)
            table.add_column("Temperature")

            for agent in agents:
                llm_config = agent.get("llm_config", agent.get("llm_params", {}))
                table.add_row(
                    agent.get("id", ""),
                    agent.get("name", ""),
                    (agent.get("personality", "")[:40] + "..." if len(agent.get("personality", "")) > 40 else agent.get("personality", "")),
                    str(llm_config.get("temperature", "-")),
                )

            self.console.print(table)
            if not agents:
                self.console.print(f"  [dim]（无 Agent）[/dim]")

    def render_llm_logs(self, logs: list) -> None:
        """渲染 LLM 调用日志"""
        if not logs:
            self.console.print("[dim]暂无 LLM 调用日志[/dim]")
            return

        table = Table(title=f"LLM 调用日志（最近 {len(logs)} 条）", border_style="blue")
        table.add_column("#", style="dim")
        table.add_column("时间")
        table.add_column("Caller")
        table.add_column("耗时")
        table.add_column("Tokens")
        table.add_column("状态")

        for i, log in enumerate(logs, 1):
            timestamp = log.get("timestamp", "")
            if "T" in timestamp:
                timestamp = timestamp.split("T")[1][:8]
            caller = log.get("caller", "")
            elapsed = f"{log.get('elapsed_ms', 0)}ms"
            tokens = log.get("token_usage", {})
            token_str = str(tokens.get("total_tokens", "-")) if tokens else "-"
            error = log.get("error", None)
            status_str = "[red]ERR[/red]" if error else "[green]OK[/green]"

            table.add_row(str(i), timestamp, caller, elapsed, token_str, status_str)

        self.console.print(table)

    def render_token_summary(self, summary: dict) -> None:
        """渲染 Token 消耗汇总"""
        table = Table(title="Token 消耗汇总", border_style="cyan")
        table.add_column("指标", style="bold")
        table.add_column("数量")

        table.add_row("LLM 调用次数", str(summary.get("llm_calls", 0)))
        table.add_row("输入 Tokens (Prompt)", f"{summary.get('prompt_tokens', 0):,}")
        table.add_row("输出 Tokens (Completion)", f"{summary.get('completion_tokens', 0):,}")
        table.add_row("总计 Tokens", f"[bold cyan]{summary.get('total_tokens', 0):,}[/bold cyan]")

        self.console.print(table)

    def render_events_list(self, events: list) -> None:
        """渲染事件列表"""
        if not events:
            self.console.print("[dim]暂无事件[/dim]")
            return

        for i, event in enumerate(events, 1):
            etype = event.get("type", "?")
            data = event.get("data", {})
            summary = str(data)[:80] + "..." if len(str(data)) > 80 else str(data)
            self.console.print(f"  [dim]#{i}[/dim] [{etype}] {summary}")

    def render_topics(self, topics: list) -> None:
        """渲染论点列表"""
        if not topics:
            self.console.print("[dim]暂无论点[/dim]")
            return

        table = Table(title="论点列表", border_style="yellow")
        table.add_column("#")
        table.add_column("标签")
        table.add_column("来源")

        for i, t in enumerate(topics, 1):
            if isinstance(t, dict):
                label = t.get("label", str(t))
                source = t.get("created_by", "-")
            else:
                label = str(t)
                source = "-"
            table.add_row(str(i), label, source)

        self.console.print(table)

    def render_config(self, config: dict) -> None:
        """渲染会话配置"""
        table = Table(title="会话配置", show_header=False, border_style="blue")
        table.add_column("参数", style="bold")
        table.add_column("值")

        for key, value in config.items():
            if key == "eval_dimensions" and isinstance(value, list):
                for dim in value:
                    if isinstance(dim, dict):
                        table.add_row(
                            f"  [{dim.get('key', '?')}] {dim.get('label', '?')}",
                            f"阈值={dim.get('threshold', '?')} | {dim.get('description', '')}"
                        )
                    else:
                        table.add_row(f"  [{dim.key}] {dim.label}", f"阈值={dim.threshold} | {dim.description}")
            else:
                table.add_row(key, str(value))

        self.console.print(table)

    def render_help(self, commands: list) -> None:
        """渲染帮助信息"""
        table = Table(title="可用命令", border_style="bright_blue")
        table.add_column("命令", style="bold cyan")
        table.add_column("说明")

        for cmd, desc in commands:
            table.add_row(cmd, desc)

        table.add_row("Enter", "继续执行下一步")
        self.console.print(table)

    def render_error(self, message: str) -> None:
        """渲染错误"""
        self.console.print(f"[bold red]✗ {message}[/bold red]")

    def render_info(self, message: str) -> None:
        """渲染信息"""
        self.console.print(f"[dim]{message}[/dim]")

    def render_stepping(self) -> None:
        """渲染步进提示"""
        self.console.print("[dim]→ 步进中...[/dim]")

    def render_topics_review(self, topics: list) -> None:
        """渲染发散轮论点审查界面"""
        table = Table(title="📋 论点审查 — 请确认或输入 /confirm 进入标准轮", border_style="yellow")
        table.add_column("#")
        table.add_column("论点标签")
        table.add_column("来源 Agent")
        table.add_column("发散轮次")

        for i, t in enumerate(topics, 1):
            if isinstance(t, dict):
                label = t.get("label", str(t))
                source = ", ".join(t.get("source_agents", [])) or "-"
                div_round = t.get("div_round", "-")
            else:
                label = str(t)
                source = "-"
                div_round = "-"
            table.add_row(str(i), label, source, str(div_round))

        self.console.print(table)
        self.console.print(
            "\n[dim]输入 [/dim][bold]/confirm[/bold][dim] 确认以上论点并进入标准轮[/dim]"
        )
