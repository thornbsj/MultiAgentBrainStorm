"""DebugSession 核心控制器 — 协调所有模块"""

import asyncio
import logging
from typing import Optional

from .client import WSClient, RESTClient
from .commands import CommandDispatcher
from .event_store import EventStore
from .models import CLIConfig
from .renderer import Renderer

logger = logging.getLogger(__name__)


class DebugSession:
    """CLI 调试会话控制器"""

    def __init__(self, config: CLIConfig):
        self.config = config
        self.ws_client = WSClient(config.ws_url)
        self.rest_client = RESTClient(config.base_url)
        self.event_store = EventStore()
        self.renderer = Renderer(no_color=config.no_color)
        self.commands = CommandDispatcher()

        self._session_id: Optional[str] = None
        self._paused_event = asyncio.Event()  # 当收到 debug_step_pause 时 set
        self._quit_requested = False
        self._session_done = False
        self._pending_review_topics: list = []  # 等待用户确认的论点列表

    async def start(self) -> None:
        """启动 CLI 调试会话"""
        self.renderer.render_welcome()

        # 1. 健康检查
        healthy = await self.rest_client.health_check()
        if not healthy:
            self.renderer.render_error(
                f"无法连接到后端 {self.config.base_url}\n"
                "   请确保后端已启动: uvicorn main:app --reload --port 8001"
            )
            return

        self.renderer.render_connected(self.config.base_url)

        # 2. 连接 WebSocket
        try:
            self.ws_client.on_message(self._handle_event)
            self.ws_client.on_reconnect(self._on_ws_reconnect)
            await self.ws_client.connect()
        except Exception as e:
            self.renderer.render_error(f"WebSocket 连接失败: {e}")
            return

        # 3. 查询/创建会话
        try:
            await self._attach_or_create()
        except Exception as e:
            self.renderer.render_error(f"会话初始化失败: {e}")
            await self.shutdown()
            return

        # 4. 进入主循环
        try:
            await self._run_loop()
        except KeyboardInterrupt:
            self.renderer.render_info("\n检测到 Ctrl+C，正在退出...")
        finally:
            await self.shutdown()

    async def _attach_or_create(self) -> None:
        """附加到现有会话或提示用户选择创建方式"""
        session_info = await self.rest_client.get_session()
        status = session_info.get("status", "idle")

        if status == "running" or status == "paused":
            self._session_id = session_info.get("session_id", "")
            phase = session_info.get("phase", "unknown")
            current_round = session_info.get("current_round", 0)
            topic = ""
            config = session_info.get("config", {})
            if config:
                topic = config.get("topic", "")
            sorted_topics = session_info.get("sorted_topics", [])
            waiting_for_confirmation = session_info.get("waiting_for_confirmation", False)

            info_parts = [f"已附加到会话 [{self._session_id[:8]}...]"]
            if topic:
                info_parts.append(f"主题: {topic}")
            info_parts.append(f"状态: {status}")
            info_parts.append(f"阶段: {phase}")
            if phase == "convergence" and sorted_topics:
                info_parts.append(f"论点数: {len(sorted_topics)}")
            if current_round:
                info_parts.append(f"轮次: {current_round}")
            self.renderer.render_info(" | ".join(info_parts))

            # 如果会话正在等待用户确认论点，直接显示审查界面
            if waiting_for_confirmation and sorted_topics and status != "done":
                self._pending_review_topics = sorted_topics  # 同步到本地状态
                self.renderer.render_topics_review(sorted_topics)
                self.renderer.render_info("请输入 /confirm 确认论点并进入标准轮，或按 Enter 进入交互式审查")
                # 设置暂停事件，让 _run_loop 直接进入交互模式
                self._paused_event.set()
                return

            # 如果是运行中的会话，自动暂停以便用户立即接管控制
            if status == "running":
                try:
                    await self.rest_client.pause()
                    self.renderer.render_info("已自动暂停会话，等待你的操作...")
                    # 设置暂停事件，让 _run_loop 直接进入交互模式
                    self._paused_event.set()
                except Exception as e:
                    self.renderer.render_info(f"暂停失败: {e}，进入监控模式")
            return

        if self.config.attach:
            self.renderer.render_error("没有正在运行的会话可附加")
            raise RuntimeError("No running session")

        # 如果有预设 topic，检查是否为 auto 模式
        if self.config.topic:
            if self.config.auto_mode:
                # Auto 模式：运行 /auto 命令
                from cli.commands import cmd_auto
                await cmd_auto(self, self.config.topic)
                return
            await self._create_normal_session(
                self.config.topic,
                self.config.topic_description or "",
                self.config.warm_start_anchors or ""
            )
            return

        # 否则进入选择模式：让用户决定是正常开始还是直接进标准轮
        self.renderer.render_info(
            "\n[bold]当前没有运行中的会话，请选择：[/bold]\n"
            "  输入主题 → 从头开始（发散轮→标准轮）\n"
            "  /convergence <主题> → 读取知识图谱，直接进入标准轮\n"
            "  /snapshot-load <会话ID> <快照名> → 从快照恢复\n"
            "  /snapshot-list → 列出所有快照\n"
        )
        # 等待用户在交互循环中发出命令或输入主题
        # 不自动创建会话，让 _run_loop 进入后由用户决定

    async def _on_ws_reconnect(self) -> None:
        """WebSocket 重连后重新同步会话状态"""
        self.renderer.render_info("WebSocket 已重连，正在同步会话状态...")
        try:
            session_info = await self.rest_client.get_session()
            new_sid = session_info.get("session_id")
            status = session_info.get("status", "idle")

            if not new_sid or status in ("idle", "done"):
                if self._session_id:
                    self.renderer.render_info("后端会话已结束")
                    self._session_done = True
                    self._paused_event.set()
                return

            self._session_id = new_sid
            waiting = session_info.get("waiting_for_confirmation", False)
            sorted_topics = session_info.get("sorted_topics", [])

            if waiting and sorted_topics:
                self._pending_review_topics = sorted_topics
                self.renderer.render_topics_review(sorted_topics)
                self.renderer.render_info("请输入 /confirm 确认论点")
                self._paused_event.set()
        except Exception as e:
            logger.warning(f"重连后同步状态失败: {e}")

    async def _create_normal_session(self, topic: str, topic_description: str = "", warm_start_anchors: str = "") -> None:
        """创建普通会话（从头开始）"""
        session_config = {
            "topic": topic,
            "topic_description": topic_description,
            "warm_start_anchors": warm_start_anchors,
            "debug_mode": True,
            "enable_diverge_mode": True,
            "enable_explicit_cache": self.config.enable_explicit_cache,
        }
        result = await self.rest_client.start_session(session_config)
        self._session_id = result.get("session_id", "")
        self.renderer.render_session_started(
            self._session_id, topic, self.config.enable_explicit_cache
        )

    async def _run_loop(self) -> None:
        """主调试循环"""
        # 如果没有会话（用户还没选择模式），直接进入交互提示
        if not self._session_id and not self._session_done:
            await self._interactive_prompt_no_session()
            if self._quit_requested or self._session_done:
                return

        # 检查当前会话是否已经处于暂停状态
        try:
            session_info = await self.rest_client.get_session()
            if session_info.get("status") == "paused":
                self.renderer.render_info("会话已暂停，等待你的操作...")
                await self._interactive_prompt()
                if self._quit_requested or self._session_done:
                    return
        except Exception as e:
            logger.debug(f"交互式提示处理异常: {e}")

        # 运行中的会话：被动监控事件，直到暂停或结束
        status_check_interval = 10  # 每 10 秒检查一次会话状态
        last_status_check = 0.0

        while not self._quit_requested and not self._session_done:
            try:
                await asyncio.wait_for(self._paused_event.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                # 超时后检查会话状态
                now = asyncio.get_event_loop().time()
                if now - last_status_check >= status_check_interval:
                    last_status_check = now
                    try:
                        info = await self.rest_client.get_session()
                        st = info.get("status", "unknown")
                        if st in ("done", "idle"):
                            if st == "done" and not self._session_done:
                                self._session_done = True
                                self.renderer.render_info("会话已结束")
                            break
                    except Exception as e:
                        logger.debug(f"轮询会话状态失败: {e}")
                continue

            # 收到暂停事件
            self._paused_event.clear()

            if self._quit_requested or self._session_done:
                break

            # 暂停状态 — 等待用户命令
            await self._interactive_prompt()

    async def _interactive_prompt_no_session(self) -> None:
        """无会话时的交互提示 — 让用户选择启动模式"""
        while not self._quit_requested and not self._session_done and not self._session_id:
            try:
                user_input = await asyncio.get_event_loop().run_in_executor(
                    None, input, "debug> "
                )
            except EOFError:
                self._quit_requested = True
                break

            user_input = user_input.strip()

            if not user_input:
                self.renderer.render_info("请输入主题，或 /convergence <主题> 直接进入标准轮")
                continue

            # 斜杠命令
            if user_input.startswith("/"):
                await self.commands.dispatch(self, user_input)
                if self._quit_requested:
                    break
                continue

            # 普通输入 = 创建新会话（从头开始）
            # 如果是 auto 模式，运行 /auto 命令
            if self.config.auto_mode:
                from cli.commands import cmd_auto
                await cmd_auto(self, user_input)
                continue

            # 提示用户输入主题描述（可选）
            self.renderer.render_info("请输入主题描述（可选，直接回车跳过）：")
            try:
                desc_input = await asyncio.get_event_loop().run_in_executor(
                    None, input, "描述> "
                )
                topic_description = desc_input.strip()
            except EOFError:
                topic_description = ""
            # 提示用户输入热启动思维锚点（可选）
            self.renderer.render_info("请输入热启动思维锚点（可选，直接回车跳过；输入后Agent首轮将以此为参考基准）：")
            try:
                anchors_input = await asyncio.get_event_loop().run_in_executor(
                    None, input, "锚点> "
                )
                warm_start_anchors = anchors_input.strip()
            except EOFError:
                warm_start_anchors = ""
            await self._create_normal_session(user_input, topic_description, warm_start_anchors)
            # 等待后端执行到第一个暂停点
            await asyncio.sleep(2)

    async def _interactive_prompt(self) -> None:
        """交互式命令提示（暂停时）"""
        while not self._quit_requested and not self._session_done:
            try:
                user_input = await asyncio.get_event_loop().run_in_executor(
                    None, input, "debug> "
                )
            except EOFError:
                self._quit_requested = True
                break

            user_input = user_input.strip()

            # 空行 = 步进（论点审查时自动确认论点）
            if not user_input:
                if self._pending_review_topics:
                    from cli.commands import cmd_confirm
                    await cmd_confirm(self, "")
                    # 确认后清除状态，让主循环重新检查会话状态
                    return
                await self.do_step()
                break

            # 斜杠命令
            if user_input.startswith("/"):
                await self.commands.dispatch(self, user_input)
                if self._quit_requested:
                    break
                continue

            self.renderer.render_info("输入 /help 查看命令，或按 Enter 继续")

    async def do_step(self) -> None:
        """调用后端步进 API"""
        if not self._session_id:
            self.renderer.render_error("没有活跃的会话")
            return
        if self._pending_review_topics:
            self.renderer.render_error("当前正在等待论点确认，请使用 /confirm 或按 Enter 进行论点审查")
            return
        try:
            self.renderer.render_stepping()
            await self.rest_client.step(self._session_id)
        except Exception as e:
            self.renderer.render_error(f"步进请求失败: {e}")

    async def wait_for_pause(self) -> None:
        """等待下一个暂停事件"""
        self._paused_event.clear()
        try:
            await asyncio.wait_for(self._paused_event.wait(), timeout=120)
        except asyncio.TimeoutError:
            self.renderer.render_info("等待超时（120s），可能节点执行时间较长")

    async def _handle_event(self, event: dict) -> None:
        """处理接收到的 WebSocket 事件"""
        event_type = event.get("type", "")
        data = event.get("data", {})

        # 存储事件
        self.event_store.append(event)

        # 轮次边界检测 — 清空当前轮缓存
        if event_type in ("round_start", "micro_round_start", "macro_round_start"):
            self.event_store.clear_round()

        # 渲染事件（llm_call 不渲染）
        if event_type != "llm_call":
            self.renderer.render_event(event)

        # 调试暂停
        if event_type == "debug_step_pause":
            label = data.get("label", "")
            phase = data.get("phase", "")
            self.renderer.render_debug_pause(label, phase)
            self._paused_event.set()

        # 论点审查（发散轮→标准轮过渡）
        elif event_type == "topics_review":
            topics = data.get("topics", [])
            self._pending_review_topics = topics
            self.renderer.render_topics_review(topics)
            self._paused_event.set()

        # 会话结束
        elif event_type in ("session_complete", "session_done"):
            self._session_done = True
            self._paused_event.set()  # 唤醒主循环退出

    async def shutdown(self) -> None:
        """优雅退出"""
        self.renderer.render_info("正在断开连接...")
        await self.ws_client.disconnect()
        await self.rest_client.close()
        self.renderer.render_info("已退出 CLI 调试工具")
