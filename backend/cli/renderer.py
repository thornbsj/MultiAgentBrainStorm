"""终端 UI 渲染器（基于 rich）"""

import json
from typing import List

from rich.console import Console
from rich.panel import Panel
from rich.tree import Tree
from rich.rule import Rule

from .renderer_tables import RendererTablesMixin


class Renderer(RendererTablesMixin):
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

    def render_session_started(self, session_id: str, topic: str, enable_explicit_cache: bool = True) -> None:
        """渲染会话启动"""
        cache_status = "[green]显式缓存: ON[/green]" if enable_explicit_cache else "[yellow]显式缓存: OFF[/yellow]"
        self.console.print(
            f"[green]✓[/green] 会话已启动 [dim]{session_id[:8]}...[/dim]\n"
            f"  主题: [bold]{topic}[/bold]\n"
            f"  模式: [yellow]调试模式[/yellow]（每步暂停）\n"
            f"  {cache_status}"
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
        agent_id = data.get("agent_id", "Unknown")
        agent_name = data.get("agent_name", agent_id)
        action_type = data.get("action") or data.get("action_type", "speak")
        content = data.get("content", "")
        thinking = data.get("thinking", "")

        if action_type == "speak":
            icon, style = "💬", "cyan"
        elif action_type == "think":
            icon, style = "💭", "dim"
        elif action_type == "vote":
            icon, style = "🗳️", "yellow"
        else:
            icon, style = "▶", "white"

        self.console.print(
            f"\n{icon} [bold green]{agent_name}[/bold green] ([dim]{agent_id}[/dim]):"
        )

        if thinking:
            self.console.print(
                Panel(
                    thinking[:300] + ("..." if len(thinking) > 300 else ""),
                    title="💭 思考过程",
                    border_style="bright_black",
                    style="dim italic",
                )
            )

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
        strategy = data.get("strategy", "")
        acd = data.get("acd")
        strategy_label = {
            "diverge": "发散（拓宽视野）",
            "deep_cultivate": "垂直深耕（向下挖掘）",
        }.get(strategy, "")
        line = f"[yellow]轮次 {round_num} 开始[/yellow]"
        if strategy_label:
            line += f"  策略: [bold cyan]{strategy_label}[/bold cyan]"
        if acd is not None and acd > 0:
            line += f"  ACD: [bold]{acd}[/bold]"
        self.console.print(Rule(line, style="yellow"))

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
        summary = data.get("summary", "")
        if summary:
            self.console.print(f"  {summary}")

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
            cache_info = data.get("cache_info", {})
            cached = cache_info.get("cached_tokens", 0)
            if cached:
                meta_line += f" | [green]cache_hit: {cached:,}[/green]"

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

    def render_error(self, message: str) -> None:
        """渲染错误"""
        self.console.print(f"[bold red]✗ {message}[/bold red]")

    def render_warning(self, message: str) -> None:
        """渲染警告"""
        self.console.print(f"[yellow]⚠ {message}[/yellow]")

    def render_info(self, message: str) -> None:
        """渲染信息"""
        self.console.print(f"[dim]{message}[/dim]")

    def render_stepping(self) -> None:
        """渲染步进提示"""
        self.console.print("[dim]→ 步进中...[/dim]")
