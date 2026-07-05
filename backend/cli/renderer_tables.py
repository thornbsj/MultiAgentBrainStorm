"""Table and score rendering methods extracted from renderer.py."""

import json

from rich.table import Table


class RendererTablesMixin:
    """Mixin providing table and score rendering methods.

    Expects the host class to provide ``self.console`` (a ``rich.Console``).
    """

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
            personality = agent.get("personality", "")
            table.add_row(
                agent.get("id", ""),
                agent.get("name", ""),
                personality[:40] + "..." if len(personality) > 40 else personality,
                str(llm_config.get("temperature", "-")),
            )

        self.console.print(table)

    def render_agents_grouped(self, data: dict) -> None:
        """渲染分组 Agent 列表（发散轮 + 标准轮）"""
        for group_key, group_label in [
            ("divergence", "发散轮 Agent"),
            ("convergence", "标准轮 Agent"),
        ]:
            agents = data.get(group_key, [])
            table = Table(title=group_label, border_style="green")
            table.add_column("ID", style="bold")
            table.add_column("名称")
            table.add_column("性格", max_width=40)
            table.add_column("Temperature")

            for agent in agents:
                llm_config = agent.get("llm_config", agent.get("llm_params", {}))
                personality = agent.get("personality", "")
                table.add_row(
                    agent.get("id", ""),
                    agent.get("name", ""),
                    personality[:40] + "..." if len(personality) > 40 else personality,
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

        cached = summary.get("cached_tokens", 0)
        cache_creation = summary.get("cache_creation_tokens", 0)
        if cached or cache_creation:
            table.add_row("缓存命中 Tokens", f"[green]{cached:,}[/green]")
            table.add_row("缓存创建 Tokens", f"[yellow]{cache_creation:,}[/yellow]")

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
                _render_eval_dimensions_table(table, value)
            else:
                table.add_row(key, str(value))

        self.console.print(table)

    def render_agent_dimensions(self, agents: list, dimensions: list) -> None:
        """渲染 Agent 维度分配表格"""
        dim_map = {d.get("key", ""): d.get("label", d.get("key", "")) for d in dimensions}

        table = Table(title="标准轮 Agent 评分维度分配", border_style="magenta")
        table.add_column("Agent", style="bold")
        table.add_column("分配的维度")
        table.add_column("状态")

        for agent in agents:
            name = agent.get("name", agent.get("id", "?"))
            keys = agent.get("eval_dimension_keys", []) or []
            if keys:
                labels = [f"{dim_map.get(k, k)}" for k in keys]
                dim_str = ", ".join(labels)
                invalid = [k for k in keys if k not in dim_map]
                status = f"[red]{len(invalid)}个无效[/red]" if invalid else "[green]OK[/green]"
            else:
                dim_str = "全部维度（未配置）"
                status = "[yellow]默认[/yellow]"
            table.add_row(name, dim_str, status)

        self.console.print(table)

    def render_graph_score(self, result: dict) -> None:
        """渲染知识图谱评分结果"""
        div = result.get("divergence", {})
        conv = result.get("convergence", {})

        self.console.print()
        self._render_div_score_table(div)
        self.console.print()
        self._render_conv_score_table(conv)
        self.console.print()

    def _render_div_score_table(self, div: dict) -> None:
        """渲染发散轮指标表格。"""
        div_table = Table(title="💡 发散轮指标", border_style="cyan")
        div_table.add_column("指标", style="bold")
        div_table.add_column("值", justify="right")
        div_table.add_column("健康范围")
        div_table.add_column("状态")

        if not div.get("computable"):
            self.console.print(f"[yellow]发散轮：{div.get('reason', '无法计算')}[/yellow]")
            return

        n = div.get("node_count", 0)
        self.console.print(f"[dim]有效观点数：{n}[/dim]")

        sd = div.get("SD")
        sd_str = f"{sd:.4f}" if sd is not None else "—"
        sd_status = "[red]⚠ 过低（< 0.3）[/red]" if (sd is not None and sd < 0.3) else "[green]✓ 正常[/green]"
        div_table.add_row("SD（语义离散度）", sd_str, "[0, 2]，≥ 0.3", sd_status)

        acd = div.get("ACD")
        acd_str = f"{acd:.2f}" if acd is not None and acd > 0 else "—"
        if acd is not None and acd > 0:
            acd_status = "[yellow]⚠ 偏浅（< 1.5）[/yellow]" if acd < 1.5 else "[green]✓ 正常（≥ 1.5）[/green]"
        else:
            acd_status = "—"
        div_table.add_row("ACD（平均链深度）", acd_str, "≥ 1.5", acd_status)

        self.console.print(div_table)

    def _render_conv_score_table(self, conv: dict) -> None:
        """渲染标准轮指标表格。"""
        conv_table = Table(title="🎯 标准轮指标", border_style="magenta")
        conv_table.add_column("指标", style="bold")
        conv_table.add_column("值", justify="right")

        if not conv.get("computable"):
            self.console.print(f"[yellow]标准轮：{conv.get('reason', '无法计算')}[/yellow]")
            return

        n = conv.get("node_count", 0)
        self.console.print(f"[dim]已评估节点：{n}[/dim]")

        dc = conv.get("DC", {})
        dim_labels = {
            "novelty": "新颖性",
            "impact": "影响力",
            "feasibility": "可行性",
            "reuse": "复用性",
        }
        for dim_key, val in dc.items():
            if dim_key == "overall":
                continue
            label = dim_labels.get(dim_key, dim_key)
            conv_table.add_row(f"{label} 争议系数 (DC)", f"{val:.4f}")

        overall_val = dc.get("overall")
        if overall_val is not None:
            conv_table.add_row("总体争议系数 (Overall DC)", f"{overall_val:.4f}")

        self.console.print(conv_table)

    def render_help(self, commands: list) -> None:
        """渲染帮助信息"""
        table = Table(title="可用命令", border_style="bright_blue")
        table.add_column("命令", style="bold cyan")
        table.add_column("说明")

        for cmd, desc in commands:
            table.add_row(cmd, desc)

        table.add_row("Enter", "继续执行下一步")
        self.console.print(table)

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

    def render_agent_candidates(self, div_candidates: list, conv_candidates: list) -> None:
        """渲染智能 Agent 推荐的候选角色列表（发散轮 + 标准轮各一张表）"""
        for phase_label, candidates, border in [
            ("🎨 发散轮候选角色", div_candidates, "yellow"),
            ("🎯 标准轮候选角色", conv_candidates, "green"),
        ]:
            table = Table(title=phase_label, border_style=border)
            table.add_column("#", style="bold")
            table.add_column("角色名称", style="bold cyan")
            table.add_column("简介 / 视角")
            if not candidates:
                self.console.print(f"[dim]{phase_label}：暂无候选[/dim]")
                continue
            for i, c in enumerate(candidates, 1):
                table.add_row(str(i), c.get("name", ""), c.get("summary", ""))
            self.console.print(table)

    def render_agent_generation_result(self, result: dict) -> None:
        """渲染 Agent Skill 生成结果"""
        phase = result.get("phase", "")
        phase_label = "发散轮" if phase == "div" else "标准轮"
        agent_ids = result.get("agent_ids", [])
        errors = result.get("errors", {}) or {}
        backup_dir = result.get("backup_dir", "")

        self.console.print(f"\n[bold]{phase_label} Agent 生成完成[/bold]")
        self.console.print(f"  [green]✓[/green] 成功：{len(agent_ids)} 个")
        if agent_ids:
            self.console.print(f"    IDs: {', '.join(agent_ids)}")
        if errors:
            self.console.print(f"  [red]✗[/red] 失败：{len(errors)} 个")
            for aid, err in errors.items():
                self.console.print(f"    - {aid}: {err}")
        if backup_dir:
            self.console.print(f"  [dim]旧配置已备份到: {backup_dir}[/dim]")


def _render_eval_dimensions_table(table, dimensions: list) -> None:
    """Helper to render eval dimension rows in a config table."""
    for dim in dimensions:
        if isinstance(dim, dict):
            table.add_row(
                f"  [{dim.get('key', '?')}] {dim.get('label', '?')}",
                f"阈值={dim.get('threshold', '?')} | {dim.get('description', '')}",
            )
        else:
            table.add_row(
                f"  [{dim.key}] {dim.label}",
                f"阈值={dim.threshold} | {dim.description}",
            )
