"""斜杠命令注册与分发"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Callable, Awaitable, List, Tuple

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
        self.register("convergence", cmd_convergence, "直接进入标准轮 [topic] 或 [graph_path]")
        self.register("save-graph", cmd_save_graph, "保存知识图谱到本地 [path]")
        self.register("snapshot-save", cmd_snapshot_save, "保存当前会话的完整快照 [name]")
        self.register("snapshot-load", cmd_snapshot_load, "加载快照并恢复会话 <session_id> <name>")
        self.register("snapshot-list", cmd_snapshot_list, "列出所有快照 [session_id]")
        self.register("eval-dimensions", cmd_eval_dimensions, "管理默认评分维度配置（持久化）")


# ──── 命令实现 ────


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
    
    # 解析命名参数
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
        except Exception:
            pass

    if not topics:
        session.renderer.render_error("暂无可确认的论点，请先等待发散轮完成")
        return

    # 标准化论点格式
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
                "id": str(t),
                "label": str(t),
                "source_agents": [],
                "div_round": 0,
            })

    # 交互式论点审查循环
    while True:
        session.renderer.render_info("")
        session.renderer.render_info("[bold]=== 论点审查 ===[/bold]")
        session.renderer.render_info("操作: 编辑标题(e) 删除(d) 上移(u) 下移(v) 重新排序(r) 确认并提交(done)")
        session.renderer.render_info("或直接输入 /confirm [--guidance 描述] [--dimensions] 快速确认")

        # 显示当前论点列表
        for idx, topic in enumerate(editable, 1):
            agents = ", ".join(topic.get("source_agents", [])) or "-"
            session.renderer.render_info(
                f"  {idx}. [{topic['label']}] (来源: {agents}, 轮次: {topic.get('div_round', '-')})"
            )

        try:
            action = (await asyncio.get_event_loop().run_in_executor(
                None, input, "请选择操作: "
            )).strip().lower()
        except EOFError:
            break

        if not action or action == "done":
            if not editable:
                session.renderer.render_error("至少需要保留一个论点")
                continue
            break

        # 斜杠命令：直接转发到快速确认流程
        if action.startswith("/"):
            # 递归处理，但跳过交互式审查，直接用当前 editable 列表
            await _confirm_submit(session, editable, action)
            return

        elif action == "e":
            try:
                range_hint = f"1-{len(editable)}"
                idx_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  要编辑的论点编号 [{range_hint}]: "
                )).strip()
                idx = int(idx_str) - 1
                if 0 <= idx < len(editable):
                    new_label = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"  新标题 (当前: {editable[idx]['label']}): "
                    )).strip()
                    if new_label:
                        editable[idx]["label"] = new_label
                        session.renderer.render_info("  已更新")
                    else:
                        session.renderer.render_info("  未更改")
                else:
                    session.renderer.render_error(f"无效的编号，请输入 {range_hint} 范围内的数字")
            except ValueError:
                session.renderer.render_error("请输入有效数字")

        elif action == "d":
            try:
                range_hint = f"1-{len(editable)}"
                idx_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  要删除的论点编号 [{range_hint}]: "
                )).strip()
                idx = int(idx_str) - 1
                if 0 <= idx < len(editable):
                    removed = editable.pop(idx)
                    session.renderer.render_info(f"  已删除: {removed['label']}")
                else:
                    session.renderer.render_error(f"无效的编号，请输入 {range_hint} 范围内的数字")
            except ValueError:
                session.renderer.render_error("请输入有效数字")

        elif action == "u":
            try:
                range_hint = f"2-{len(editable)}" if len(editable) > 1 else "无可上移项"
                idx_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  要上移的论点编号 [{range_hint}]: "
                )).strip()
                idx = int(idx_str) - 1
                if 0 < idx < len(editable):
                    editable[idx - 1], editable[idx] = editable[idx], editable[idx - 1]
                    session.renderer.render_info(f"  已上移: {editable[idx - 1]['label']}")
                else:
                    session.renderer.render_error("无效的编号（已置顶或列表为空）")
            except ValueError:
                session.renderer.render_error("请输入有效数字")

        elif action == "v":
            try:
                range_hint = f"1-{len(editable) - 1}" if len(editable) > 1 else "无可下移项"
                idx_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  要下移的论点编号 [{range_hint}]: "
                )).strip()
                idx = int(idx_str) - 1
                if 0 <= idx < len(editable) - 1:
                    editable[idx], editable[idx + 1] = editable[idx + 1], editable[idx]
                    session.renderer.render_info(f"  已下移: {editable[idx + 1]['label']}")
                else:
                    session.renderer.render_error("无效的编号（已置底或列表为空）")
            except ValueError:
                session.renderer.render_error("请输入有效数字")

        elif action == "r":
            try:
                indices = ", ".join(str(i) for i in range(1, len(editable) + 1))
                order_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  请输入新顺序（空格分隔的编号，如 {indices}）: "
                )).strip()
                order = [int(x) - 1 for x in order_str.split()]
                if len(order) == len(editable) and sorted(order) == list(range(len(editable))):
                    editable = [editable[i] for i in order]
                    session.renderer.render_info("  已重新排序")
                else:
                    session.renderer.render_error("顺序无效，请确保包含所有编号且不重复")
            except ValueError:
                session.renderer.render_error("请输入有效的编号序列")

        else:
            session.renderer.render_info("未知操作，请重新选择")

    # 用户完成编辑，提交确认
    await _confirm_submit(session, editable, None)


async def _confirm_submit(
    session: "DebugSession",
    topics: list,
    slash_cmd: str | None = None,
) -> None:
    """提交论点确认。slash_cmd 为可选的 /confirm 命令字符串。"""
    import shlex

    conv_guidance = ""
    configure_dimensions = False

    # 如果提供了斜杠命令，解析其中的参数
    if slash_cmd:
        try:
            parsed = shlex.split(slash_cmd[1:])  # 去掉开头的 /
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

    # 如果未通过 --guidance 指定，交互式询问
    if not conv_guidance and not slash_cmd:
        try:
            guidance_input = await asyncio.get_event_loop().run_in_executor(
                None, input, "请输入标准轮指导性描述（可选，直接回车跳过）: "
            )
            conv_guidance = guidance_input.strip()
        except EOFError:
            pass

    # 交互式配置评分维度
    eval_dimensions = None
    if configure_dimensions:
        eval_dimensions = await _interactive_dimension_config(session)
    elif not conv_guidance and not slash_cmd:
        try:
            dim_choice = await asyncio.get_event_loop().run_in_executor(
                None, input, "是否要配置评分维度？(y/N): "
            )
            if dim_choice.strip().lower() == "y":
                eval_dimensions = await _interactive_dimension_config(session)
        except EOFError:
            pass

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
    except Exception:
        pass
    
    # 如果没有当前配置，从持久化默认配置加载
    if not current_dims:
        try:
            dims_data = await session.rest_client.get_default_eval_dimensions()
            if dims_data:
                current_dims = [EvalDimension(**d) if isinstance(d, dict) else d for d in dims_data]
        except Exception:
            pass
        # 最后的回退：使用硬编码默认值
        if not current_dims:
            from models.session import _default_eval_dimensions
            current_dims = _default_eval_dimensions()
    
    session.renderer.render_info("\n[bold]=== 评分维度配置 ===[/bold]")
    session.renderer.render_info("默认维度如下，你可以编辑或删除它们，也可以添加新维度")
    
    dimensions = []
    for d in current_dims:
        dimensions.append({
            "key": d.key,
            "label": d.label,
            "description": d.description,
            "threshold": d.threshold,
        })
    
    while True:
        # 显示当前维度列表
        session.renderer.render_info("\n当前维度列表:")
        for idx, dim in enumerate(dimensions, 1):
            session.renderer.render_info(
                f"  {idx}. [{dim['key']}] {dim['label']} "
                f"(阈值: {dim['threshold']}) - {dim['description'][:40]}..."
            )
        
        session.renderer.render_info("\n操作: 添加维度(a) 删除维度(d) 编辑维度(e) 完成(done)")
        try:
            action = (await asyncio.get_event_loop().run_in_executor(
                None, input, "请选择操作: "
            )).strip().lower()
        except EOFError:
            break
        
        if action == "done" or action == "":
            if not dimensions:
                session.renderer.render_error("至少需要一个维度")
                continue
            break
        
        elif action == "a":
            try:
                key = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  维度key (英文，如 'creativity'): "
                )).strip()
                label = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  维度标签 (中文，如 '创造性'): "
                )).strip()
                desc = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  维度说明 (1-5分说明): "
                )).strip()
                thresh_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  最低阈值 (1.0-5.0, 默认 2.0): "
                )).strip()
                threshold = float(thresh_str) if thresh_str else 2.0
                if not key or not label:
                    session.renderer.render_error("key和标签不能为空")
                    continue
                dimensions.append({
                    "key": key, "label": label,
                    "description": desc, "threshold": threshold
                })
                session.renderer.render_info(f"  已添加维度: [{key}] {label}")
            except ValueError:
                session.renderer.render_error("阈值必须是数字")
        
        elif action == "d":
            try:
                range_hint = f"1-{len(dimensions)}"
                idx_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  要删除的维度编号 [{range_hint}]: "
                )).strip()
                idx = int(idx_str) - 1
                if 0 <= idx < len(dimensions):
                    removed = dimensions.pop(idx)
                    session.renderer.render_info(f"  已删除: [{removed['key']}] {removed['label']}")
                else:
                    session.renderer.render_error(f"无效的编号，请输入 {range_hint} 范围内的数字")
            except ValueError:
                session.renderer.render_error("请输入有效数字")
        
        elif action == "e":
            try:
                range_hint = f"1-{len(dimensions)}"
                idx_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  要编辑的维度编号 [{range_hint}]: "
                )).strip()
                idx = int(idx_str) - 1
                if 0 <= idx < len(dimensions):
                    dim = dimensions[idx]
                    session.renderer.render_info(f"  编辑 [{dim['key']}] {dim['label']}:")
                    new_key = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"    key (当前: {dim['key']}): "
                    )).strip()
                    new_label = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"    标签 (当前: {dim['label']}): "
                    )).strip()
                    new_desc = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"    说明 (当前: {dim['description'][:30]}...): "
                    )).strip()
                    new_thresh_str = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"    阈值 (当前: {dim['threshold']}): "
                    )).strip()
                    if new_key: dim['key'] = new_key
                    if new_label: dim['label'] = new_label
                    if new_desc: dim['description'] = new_desc
                    if new_thresh_str: dim['threshold'] = float(new_thresh_str)
                    session.renderer.render_info("  已更新")
                else:
                    session.renderer.render_error(f"无效的编号，请输入 {range_hint} 范围内的数字")
            except ValueError:
                session.renderer.render_error("请输入有效数字")
        
        else:
            session.renderer.render_info("未知操作，请重新选择")
    
    # 转换为 EvalDimension 对象列表
    return [EvalDimension(**d) for d in dimensions]


async def cmd_convergence(session: "DebugSession", args: str) -> None:
    """直接进入标准轮。参数可以是主题，也可以是知识图谱文件路径
    
    用法：
    /convergence [主题] [--guidance 指导语] [--order bottom_up|top_down] [--dimensions]
    /convergence /path/to/graph.json [--guidance 指导语] [--dimensions]
    """
    import shlex
    
    # 解析参数
    try:
        parsed = shlex.split(args)
    except ValueError:
        parsed = [args]  # 如果解析失败，当作单个参数处理
    
    topic = None
    graph_path = None
    traversal_order = "bottom_up"  # 默认从下往上
    conv_guidance = ""  # 标准轮指导语
    configure_dimensions = False  # 是否配置评分维度
    
    # 解析命名参数
    remaining_args = []
    i = 0
    while i < len(parsed):
        if parsed[i] == "--guidance" and i + 1 < len(parsed):
            conv_guidance = parsed[i + 1]
            i += 2
        elif parsed[i] == "--order" and i + 1 < len(parsed):
            traversal_order = parsed[i + 1]
            i += 2
        elif parsed[i] == "--dimensions":
            configure_dimensions = True
            i += 1
        else:
            remaining_args.append(parsed[i])
            i += 1
    
    # 处理剩余的位置参数
    if remaining_args:
        arg = remaining_args[0]
        # 判断是否为文件路径（以 .json 结尾或包含 / 或 \）
        if arg.endswith(".json") or "/" in arg or "\\" in arg:
            graph_path = arg
            # 尝试从图谱文件中读取 topic 和 traversal_order
            import json
            import os
            if os.path.exists(graph_path):
                with open(graph_path, "r", encoding="utf-8") as f:
                    graph_data = json.load(f)
                topic_nodes = [n for n in graph_data.get("nodes", []) if n.get("type") == "topic"]
                if topic_nodes:
                    topic = topic_nodes[0].get("label")
                # 读取图谱中保存的遍历顺序
                if "traversal_order" in graph_data:
                    traversal_order = graph_data["traversal_order"]
            else:
                session.renderer.render_error(f"文件不存在: {graph_path}")
                return
        else:
            topic = arg

    # 如果当前有运行中的会话，先提示
    try:
        status = await session.rest_client.get_session()
        if status.get("status") in ("running", "paused"):
            session.renderer.render_error("请先重置当前会话: /quit 后重新启动")
            return
    except Exception:
        pass

    # 如果未通过 --guidance 指定，交互式询问
    if not conv_guidance:
        try:
            guidance_input = await asyncio.get_event_loop().run_in_executor(
                None, input, "请输入标准轮指导性描述（可选，直接回车跳过）: "
            )
            conv_guidance = guidance_input.strip()
        except EOFError:
            pass

    # 交互式配置评分维度
    eval_dimensions = None
    if configure_dimensions:
        eval_dimensions = await _interactive_dimension_config(session)
    elif not conv_guidance:
        # 如果既没有 guidance 也没有 --dimensions，询问是否要配置维度
        try:
            dim_choice = await asyncio.get_event_loop().run_in_executor(
                None, input, "是否要配置评分维度？(y/N): "
            )
            if dim_choice.strip().lower() == "y":
                eval_dimensions = await _interactive_dimension_config(session)
        except EOFError:
            pass

    try:
        result = await session.rest_client.start_convergence_with_path(
            topic=topic, debug_mode=True, graph_path=graph_path,
            eval_traversal_order=traversal_order,
            conv_guidance=conv_guidance,
            eval_dimensions=eval_dimensions
        )
        session_id = result.get("session_id", "")
        topic_count = result.get("topic_count", 0)
        actual_topic = result.get("topic", topic or "未命名")
        order_label = "从下往上" if traversal_order == "bottom_up" else "从上往下"
        session._session_id = session_id
        
        guidance_hint = f" [指导: {conv_guidance[:30]}...]" if conv_guidance else ""
        dim_hint = f" [维度: {len(eval_dimensions)}个]" if eval_dimensions else ""
        session.renderer.render_info(
            f"已加载 {topic_count} 个论点 [{actual_topic}]，进入标准轮 [会话: {session_id[:8]}...] [顺序: {order_label}]{guidance_hint}{dim_hint}"
        )
    except Exception as e:
        session.renderer.render_error(f"启动标准轮失败: {e}")


async def cmd_save_graph(session: "DebugSession", args: str) -> None:
    """保存知识图谱到本地"""
    import os
    from config import app_config

    save_path = args.strip()
    if not save_path:
        # 默认保存到 data/ 目录下
        os.makedirs(app_config.DATA_DIR, exist_ok=True)
        save_path = os.path.join(app_config.DATA_DIR, "knowledge_graph_export.json")

    try:
        actual_path = await session.rest_client.save_graph(save_path)
        session.renderer.render_info(f"知识图谱已保存到: {actual_path}")
    except Exception as e:
        session.renderer.render_error(f"保存失败: {e}")


async def cmd_snapshot_save(session: "DebugSession", args: str) -> None:
    """保存当前会话的完整快照
    
    用法：
    /snapshot-save [快照名称]
    
    快照名称可选，如果不提供则自动生成时间戳名称。
    快照包含：知识图谱、会话状态、LLM调用历史、Agent行动日志
    """
    if not session._session_id:
        session.renderer.render_error("没有活跃的会话")
        return

    snapshot_name = args.strip()
    
    try:
        result = await session.rest_client.save_snapshot(
            session_id=session._session_id,
            snapshot_name=snapshot_name
        )
        session.renderer.render_info(result.get("message", "快照已保存"))
        session.renderer.render_info(f"快照目录: {result.get('snapshot_dir', '')}")
        next_action = result.get("next_action", "")
        if next_action:
            session.renderer.render_info(f"下一步: {next_action}")
    except Exception as e:
        session.renderer.render_error(f"保存快照失败: {e}")


async def cmd_snapshot_load(session: "DebugSession", args: str) -> None:
    """加载快照并恢复会话（自动恢复执行）
    
    用法：
    /snapshot-load <会话ID> <快照名称>
    
    注意：加载快照前需要先退出当前会话（/quit）
    加载后会自动从快照状态恢复图执行，到达第一个暂停点后等待用户操作。
    """
    parts = args.strip().split()
    if len(parts) < 2:
        session.renderer.render_error("用法: /snapshot-load <会话ID> <快照名称>")
        return
    
    session_id = parts[0]
    snapshot_name = parts[1]
    
    try:
        # 1. 加载快照
        result = await session.rest_client.load_snapshot(
            session_id=session_id,
            snapshot_name=snapshot_name
        )
        session.renderer.render_info(result.get("message", "快照已加载"))
        
        # 更新当前会话 ID
        session_state = result.get("session_state", {})
        session._session_id = session_state.get("session_id", session_id)
        
        session.renderer.render_info(f"  阶段: {session_state.get('phase', '')}")
        session.renderer.render_info(f"  发散轮: {session_state.get('div_round', 0)}")
        session.renderer.render_info(f"  主题: {session_state.get('topic', '')}")
        
        next_action = result.get("next_action", "")
        next_hint = result.get("next_action_hint", "")
        if next_hint:
            session.renderer.render_info(f"  下一步: {next_hint}")
        
        session.renderer.render_info("")
        session.renderer.render_info("正在从快照恢复执行...")
        
        # 2. 自动恢复图执行
        resume_result = await session.rest_client.resume_snapshot(
            session_id=session_id,
            snapshot_name=snapshot_name
        )
        session.renderer.render_info(resume_result.get("message", "已恢复执行"))
        session.renderer.render_info("等待执行到达第一个暂停点...")
        
    except Exception as e:
        session.renderer.render_error(f"加载快照失败: {e}")


async def cmd_snapshot_list(session: "DebugSession", args: str) -> None:
    """列出所有快照
    
    用法：
    /snapshot-list [会话ID]
    
    如果不提供会话ID，则列出所有会话的快照。
    """
    session_id = args.strip()
    
    try:
        result = await session.rest_client.list_snapshots(session_id)
        snapshots = result.get("snapshots", [])
        
        if not snapshots:
            session.renderer.render_info("没有找到快照")
            return
        
        session.renderer.render_info(f"共找到 {len(snapshots)} 个快照：")
        session.renderer.render_info("")
        
        for snap in snapshots:
            meta = snap.get("state_summary", {})
            stats = snap.get("stats", {})
            next_action = snap.get("next_action", "")
            session.renderer.render_info(
                f"  [{snap.get('session_id', '')}] {snap.get('snapshot_name', '')}"
            )
            session.renderer.render_info(
                f"    时间: {snap.get('created_at', '')}"
            )
            div_round = meta.get("div_round", 0)
            macro_idx = meta.get("current_macro_index", 0)
            micro_round = meta.get("current_micro_round", 0)
            eval_idx = meta.get("eval_current_node_index", 0)
            eval_queue_len = meta.get("eval_node_queue_length", 0)
            
            round_info = f"阶段: {meta.get('phase', '')}"
            if div_round:
                round_info += f", 发散轮: {div_round}"
            if eval_queue_len:
                round_info += f", 评估节点: {eval_idx + 1}/{eval_queue_len}"
            if macro_idx or micro_round:
                round_info += f", 大回合: {macro_idx + 1}, 小回合: {micro_round}"
            
            session.renderer.render_info(f"    {round_info}")
            if next_action:
                session.renderer.render_info(f"    下一步: {next_action}")
            session.renderer.render_info(
                f"    图谱: {stats.get('graph_nodes_count', 0)} 节点, "
                f"{stats.get('graph_edges_count', 0)} 边"
            )
            session.renderer.render_info(
                f"    LLM调用: {stats.get('llm_calls_count', 0)}, "
                f"行动: {stats.get('action_log_count', 0)}"
            )
            session.renderer.render_info("")
    except Exception as e:
        session.renderer.render_error(f"列出快照失败: {e}")


async def cmd_eval_dimensions(session: "DebugSession", args: str) -> None:
    """管理默认评分维度配置（持久化到文件）
    
    用法：
    /eval-dimensions
    
    进入交互式界面，可添加、删除、编辑维度，完成后持久化保存。
    输入 /eval-dimensions --reset 可直接重置为硬编码默认值。
    """
    # 支持 --reset 快捷操作
    if args.strip() == "--reset":
        try:
            result = await session.rest_client.reset_default_eval_dimensions()
            dims = result.get("dimensions", [])
            session.renderer.render_info(result.get("message", "已重置"))
            session.renderer.render_config({"eval_dimensions": dims})
        except Exception as e:
            session.renderer.render_error(f"重置维度失败: {e}")
        return

    # 1. 获取当前默认维度
    try:
        current_dims = await session.rest_client.get_default_eval_dimensions()
    except Exception as e:
        session.renderer.render_error(f"获取维度配置失败: {e}")
        return

    dimensions = []
    for d in current_dims:
        if isinstance(d, dict):
            dimensions.append(d)
        else:
            dimensions.append({
                "key": d.key,
                "label": d.label,
                "description": d.description,
                "threshold": d.threshold,
            })

    # 2. 交互式编辑循环
    while True:
        session.renderer.render_info("")
        session.renderer.render_info("[bold]=== 默认评分维度配置 ===[/bold]")
        session.renderer.render_info("此配置将持久化保存，作为新会话的默认维度")

        # 显示当前维度列表
        if dimensions:
            session.renderer.render_info("\n当前维度列表:")
            for idx, dim in enumerate(dimensions, 1):
                session.renderer.render_info(
                    f"  {idx}. [{dim['key']}] {dim['label']} "
                    f"(阈值: {dim['threshold']}) - {dim['description'][:50]}..."
                )
        else:
            session.renderer.render_info("\n（暂无维度，请添加）")

        session.renderer.render_info("\n操作: 添加维度(a) 删除维度(d) 编辑维度(e) 重置默认(r) 完成(done)")
        try:
            action = (await asyncio.get_event_loop().run_in_executor(
                None, input, "请选择操作: "
            )).strip().lower()
        except EOFError:
            break

        if action == "done" or action == "":
            if not dimensions:
                session.renderer.render_error("至少需要一个维度")
                continue
            break

        elif action == "a":
            try:
                key = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  维度key (英文，如 'creativity'): "
                )).strip()
                label = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  维度标签 (中文，如 '创造性'): "
                )).strip()
                desc = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  维度说明 (1-5分说明): "
                )).strip()
                thresh_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  最低阈值 (1.0-5.0, 默认 2.0): "
                )).strip()
                threshold = float(thresh_str) if thresh_str else 2.0
                if not key or not label:
                    session.renderer.render_error("key和标签不能为空")
                    continue
                dimensions.append({
                    "key": key, "label": label,
                    "description": desc, "threshold": threshold
                })
                session.renderer.render_info(f"  已添加维度: [{key}] {label}")
            except ValueError:
                session.renderer.render_error("阈值必须是数字")

        elif action == "d":
            try:
                range_hint = f"1-{len(dimensions)}"
                idx_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  要删除的维度编号 [{range_hint}]: "
                )).strip()
                idx = int(idx_str) - 1
                if 0 <= idx < len(dimensions):
                    removed = dimensions.pop(idx)
                    session.renderer.render_info(f"  已删除: [{removed['key']}] {removed['label']}")
                else:
                    session.renderer.render_error(f"无效的编号，请输入 {range_hint} 范围内的数字")
            except ValueError:
                session.renderer.render_error("请输入有效数字")

        elif action == "e":
            try:
                range_hint = f"1-{len(dimensions)}"
                idx_str = (await asyncio.get_event_loop().run_in_executor(
                    None, input, f"  要编辑的维度编号 [{range_hint}]: "
                )).strip()
                idx = int(idx_str) - 1
                if 0 <= idx < len(dimensions):
                    dim = dimensions[idx]
                    session.renderer.render_info(f"  编辑 [{dim['key']}] {dim['label']}:")
                    new_key = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"    key (当前: {dim['key']}): "
                    )).strip()
                    new_label = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"    标签 (当前: {dim['label']}): "
                    )).strip()
                    new_desc = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"    说明 (当前: {dim['description'][:30]}...): "
                    )).strip()
                    new_thresh_str = (await asyncio.get_event_loop().run_in_executor(
                        None, input, f"    阈值 (当前: {dim['threshold']}): "
                    )).strip()
                    if new_key: dim['key'] = new_key
                    if new_label: dim['label'] = new_label
                    if new_desc: dim['description'] = new_desc
                    if new_thresh_str: dim['threshold'] = float(new_thresh_str)
                    session.renderer.render_info("  已更新")
                else:
                    session.renderer.render_error(f"无效的编号，请输入 {range_hint} 范围内的数字")
            except ValueError:
                session.renderer.render_error("请输入有效数字")

        elif action == "r":
            try:
                confirm = (await asyncio.get_event_loop().run_in_executor(
                    None, input, "  确认重置为硬编码默认值？(y/N): "
                )).strip().lower()
                if confirm == "y":
                    result = await session.rest_client.reset_default_eval_dimensions()
                    dims = result.get("dimensions", [])
                    dimensions = []
                    for d in dims:
                        if isinstance(d, dict):
                            dimensions.append(d)
                        else:
                            dimensions.append({
                                "key": d.key, "label": d.label,
                                "description": d.description, "threshold": d.threshold,
                            })
                    session.renderer.render_info(result.get("message", "已重置"))
                else:
                    session.renderer.render_info("  已取消重置")
            except Exception as e:
                session.renderer.render_error(f"重置维度失败: {e}")

        else:
            session.renderer.render_info("未知操作，请重新选择")

    # 3. 保存并持久化
    try:
        from models.session import EvalDimension
        dim_objects = [EvalDimension(**d) for d in dimensions]
        result = await session.rest_client.save_default_eval_dimensions(dim_objects)
        session.renderer.render_info(result.get("message", "已保存维度配置"))
        session.renderer.render_config({"eval_dimensions": result.get("dimensions", [])})
    except Exception as e:
        session.renderer.render_error(f"保存维度配置失败: {e}")
