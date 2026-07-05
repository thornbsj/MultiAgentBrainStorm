"""WebSocket 客户端 + REST API 客户端封装"""

import asyncio
import json
import logging
from typing import Awaitable, Callable, List, Optional

import httpx
import websockets
from websockets.client import WebSocketClientProtocol

logger = logging.getLogger(__name__)


class WSClient:
    """异步 WebSocket 客户端，负责与后端 /ws/brainstorm 通信"""

    MAX_RECONNECT_ATTEMPTS = 10
    RECONNECT_BASE_DELAY = 1.0
    RECONNECT_MAX_DELAY = 30.0

    def __init__(self, url: str):
        self.url = url
        self._ws: Optional[WebSocketClientProtocol] = None
        self._listeners: List[Callable[[dict], Awaitable[None]]] = []
        self._reconnect_listeners: List[Callable[[], Awaitable[None]]] = []
        self._connected = asyncio.Event()
        self._running = False
        self._receive_task: Optional[asyncio.Task] = None

    async def connect(self) -> None:
        """建立 WebSocket 连接"""
        self._ws = await websockets.connect(self.url)
        self._connected.set()
        self._running = True
        self._receive_task = asyncio.create_task(self._receive_loop())

    async def disconnect(self) -> None:
        """断开连接"""
        self._running = False
        if self._receive_task:
            self._receive_task.cancel()
            try:
                await self._receive_task
            except asyncio.CancelledError:
                pass
        if self._ws:
            await self._ws.close()
            self._ws = None
        self._connected.clear()

    def on_message(self, callback: Callable[[dict], Awaitable[None]]) -> None:
        """注册消息回调"""
        self._listeners.append(callback)

    def on_reconnect(self, callback: Callable[[], Awaitable[None]]) -> None:
        """注册重连成功后的回调（用于重新同步状态）"""
        self._reconnect_listeners.append(callback)

    async def send(self, message: dict) -> None:
        """发送 JSON 消息"""
        if self._ws:
            await self._ws.send(json.dumps(message))

    @property
    def is_connected(self) -> bool:
        return self._connected.is_set()

    async def _reconnect(self) -> bool:
        """尝试重连，使用指数退避。成功返回 True，超过最大重试次数返回 False。"""
        delay = self.RECONNECT_BASE_DELAY
        for attempt in range(1, self.MAX_RECONNECT_ATTEMPTS + 1):
            if not self._running:
                return False
            logger.warning(f"WebSocket 断开，{delay:.0f}s 后尝试重连 ({attempt}/{self.MAX_RECONNECT_ATTEMPTS})...")
            await asyncio.sleep(delay)
            if not self._running:
                return False
            try:
                self._ws = await websockets.connect(self.url)
                self._connected.set()
                logger.info("WebSocket 重连成功")
                for cb in self._reconnect_listeners:
                    try:
                        await cb()
                    except Exception as e:
                        logger.error(f"重连回调异常: {e}")
                return True
            except Exception as e:
                logger.warning(f"重连失败: {e}")
                delay = min(delay * 2, self.RECONNECT_MAX_DELAY)
        return False

    async def _receive_loop(self) -> None:
        """持续接收 WS 消息并通知监听者，断开时自动重连"""
        try:
            while self._running:
                if not self._ws:
                    if not await self._reconnect():
                        logger.error("WebSocket 重连失败，已达最大重试次数")
                        break
                    continue
                try:
                    raw = await self._ws.recv()
                    data = json.loads(raw)
                    if data.get("type") == "ping":
                        await self._ws.send(json.dumps({"type": "pong"}))
                        continue
                    for listener in self._listeners:
                        try:
                            await listener(data)
                        except Exception as e:
                            logger.error(f"事件处理器异常: {e}")
                except websockets.ConnectionClosed:
                    logger.warning("WebSocket 连接已关闭")
                    self._connected.clear()
                    self._ws = None
                    if not await self._reconnect():
                        logger.error("WebSocket 重连失败，已达最大重试次数")
                        break
        except asyncio.CancelledError:
            pass


class RESTClient:
    """HTTP 客户端，封装对后端 REST API 的调用"""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self._client = httpx.AsyncClient(base_url=base_url, timeout=10.0)

    async def close(self) -> None:
        await self._client.aclose()

    async def health_check(self) -> bool:
        """健康检查"""
        try:
            resp = await self._client.get("/health")
            return resp.status_code == 200
        except Exception as e:
            logger.debug(f"健康检查失败: {e}")
            return False

    async def get_session(self) -> dict:
        """获取当前会话状态"""
        resp = await self._client.get("/api/session")
        resp.raise_for_status()
        return resp.json()

    async def start_session(self, config: dict) -> dict:
        """启动新会话"""
        resp = await self._client.post("/api/session/start", json=config)
        resp.raise_for_status()
        return resp.json()

    async def step(self, session_id: str) -> dict:
        """调试步进"""
        resp = await self._client.post("/api/session/step", json={"session_id": session_id})
        resp.raise_for_status()
        return resp.json()

    async def control(self, action: str, **kwargs) -> dict:
        """会话控制"""
        payload = {"action": action, **kwargs}
        resp = await self._client.post("/api/session/control", json=payload)
        resp.raise_for_status()
        return resp.json()

    async def pause(self) -> dict:
        """暂停会话"""
        return await self.control("pause")

    async def resume(self) -> dict:
        """恢复会话"""
        return await self.control("resume")

    async def get_agents(self) -> list:
        """获取 Agent 列表"""
        resp = await self._client.get("/api/agents")
        resp.raise_for_status()
        return resp.json()

    async def update_agent(self, agent_id: str, data: dict) -> dict:
        """更新 Agent 配置（如 eval_dimension_keys）"""
        resp = await self._client.put(f"/api/agents/{agent_id}", json=data)
        resp.raise_for_status()
        return resp.json()

    async def get_graph(self) -> dict:
        """获取知识图谱"""
        resp = await self._client.get("/api/config/graph")
        resp.raise_for_status()
        return resp.json()

    async def score_graph(self) -> dict:
        """计算知识图谱质量评分"""
        resp = await self._client.post("/api/config/graph/score", timeout=60.0)
        resp.raise_for_status()
        return resp.json()

    async def get_llm_logs(self, limit: int = 10) -> list:
        """获取 LLM 调用日志"""
        resp = await self._client.get("/api/config/logs/llm", params={"limit": limit})
        resp.raise_for_status()
        return resp.json()

    async def get_action_logs(self, limit: int = 50) -> list:
        """获取行动日志"""
        resp = await self._client.get("/api/config/logs/actions", params={"limit": limit})
        resp.raise_for_status()
        return resp.json()

    async def confirm_topics(self, session_id: str, topics: list, conv_guidance: str = "", eval_dimensions: list = None) -> dict:
        """用户确认发散轮论点，触发引擎进入标准轮"""
        payload = {
            "session_id": session_id,
            "topics": topics,
            "conv_guidance": conv_guidance,
        }
        if eval_dimensions:
            payload["eval_dimensions"] = [
                d.model_dump() if hasattr(d, 'model_dump') else d
                for d in eval_dimensions
            ]
        resp = await self._client.post("/api/session/confirm-topics", json=payload)
        resp.raise_for_status()
        return resp.json()

    async def start_convergence(self, topic: str, debug_mode: bool = False) -> dict:
        """读取 knowledge_graph.json 并直接进入标准轮"""
        resp = await self._client.post("/api/session/start-convergence", json={
            "topic": topic,
            "debug_mode": debug_mode,
        })
        resp.raise_for_status()
        return resp.json()

    async def start_convergence_with_path(
        self, topic: str = None, debug_mode: bool = False, graph_path: str = None,
        eval_traversal_order: str = "bottom_up",
        conv_guidance: str = "",
        eval_dimensions: list = None,
        enable_explicit_cache: bool = True
    ) -> dict:
        """直接进入标准轮，支持指定知识图谱文件路径、遍历顺序和指导语"""
        body = {
            "debug_mode": debug_mode,
            "conv_guidance": conv_guidance,
            "enable_explicit_cache": enable_explicit_cache,
        }
        if topic:
            body["topic"] = topic
        if graph_path:
            body["graph_path"] = graph_path
        body["eval_traversal_order"] = eval_traversal_order
        if eval_dimensions:
            body["eval_dimensions"] = [
                d.model_dump() if hasattr(d, 'model_dump') else d
                for d in eval_dimensions
            ]
        resp = await self._client.post("/api/session/start-convergence", json=body)
        resp.raise_for_status()
        return resp.json()

    async def save_graph(self, save_path: str) -> str:
        """保存当前知识图谱到指定路径"""
        import json
        resp = await self._client.get("/api/config/graph")
        resp.raise_for_status()
        graph_data = resp.json()
        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(graph_data, f, ensure_ascii=False, indent=2)
        return save_path

    # ──────────────────────────── 快照 API ────────────────────────────

    async def save_snapshot(self, session_id: str, snapshot_name: str = "") -> dict:
        """保存当前会话的完整快照"""
        body = {"session_id": session_id, "snapshot_name": snapshot_name}
        resp = await self._client.post("/api/session/snapshot/save", json=body)
        resp.raise_for_status()
        return resp.json()

    async def load_snapshot(self, session_id: str, snapshot_name: str) -> dict:
        """加载快照并恢复会话"""
        body = {"session_id": session_id, "snapshot_name": snapshot_name}
        resp = await self._client.post("/api/session/snapshot/load", json=body)
        resp.raise_for_status()
        return resp.json()

    async def list_snapshots(self, session_id: str = "") -> dict:
        """列出所有快照"""
        params = {"session_id": session_id} if session_id else {}
        resp = await self._client.get("/api/session/snapshot/list", params=params)
        resp.raise_for_status()
        return resp.json()

    async def delete_snapshot(self, session_id: str, snapshot_name: str) -> dict:
        """删除快照"""
        params = {"session_id": session_id, "snapshot_name": snapshot_name}
        resp = await self._client.delete("/api/session/snapshot/delete", params=params)
        resp.raise_for_status()
        return resp.json()

    async def resume_snapshot(self, session_id: str, snapshot_name: str) -> dict:
        """从快照恢复执行（重启图）"""
        body = {"session_id": session_id, "snapshot_name": snapshot_name}
        resp = await self._client.post("/api/session/snapshot/resume", json=body)
        resp.raise_for_status()
        return resp.json()

    # ──────────────────────────── 评分维度配置 API ────────────────────────────

    async def get_default_eval_dimensions(self) -> list:
        """获取默认评分维度配置"""
        resp = await self._client.get("/api/config/eval-dimensions")
        resp.raise_for_status()
        return resp.json().get("dimensions", [])

    async def save_default_eval_dimensions(self, dimensions: list) -> dict:
        """保存默认评分维度配置"""
        raw = [d.model_dump() if hasattr(d, "model_dump") else d for d in dimensions]
        resp = await self._client.put("/api/config/eval-dimensions", json={"dimensions": raw})
        resp.raise_for_status()
        return resp.json()

    async def reset_default_eval_dimensions(self) -> dict:
        """重置评分维度为硬编码默认值"""
        resp = await self._client.delete("/api/config/eval-dimensions")
        resp.raise_for_status()
        return resp.json()

    # ──────────────────────────── Agent 智能生成 API ────────────────────────────

    async def generate_candidates(
        self,
        topic: str,
        description: str = "",
        phase: str = "div",
        count_min: int = 4,
        count_max: int = 6,
    ) -> dict:
        """推荐角色候选列表"""
        body = {
            "topic": topic,
            "description": description,
            "phase": phase,
            "count_min": count_min,
            "count_max": count_max,
        }
        resp = await self._client.post(
            "/api/agents/generate-candidates", json=body, timeout=60.0
        )
        resp.raise_for_status()
        return resp.json()

    async def generate_skills(
        self,
        agents: list,
        topic: str,
        description: str = "",
        phase: str = "div",
    ) -> dict:
        """为确认的角色生成完整 Skill 文件"""
        body = {
            "agents": agents,
            "topic": topic,
            "description": description,
            "phase": phase,
        }
        # Skill 生成涉及多次 LLM 调用（每个 Agent 单独调用），需要较长超时
        resp = await self._client.post(
            "/api/agents/generate-skills", json=body, timeout=300.0
        )
        resp.raise_for_status()
        return resp.json()

    # ──────────────────────────── 自动生成 API ────────────────────────────

    async def generate_description(self, topic: str) -> dict:
        """基于主题自动生成主题描述"""
        resp = await self._client.post(
            "/api/session/generate-description",
            json={"topic": topic},
            timeout=60.0,
        )
        resp.raise_for_status()
        return resp.json()

    async def generate_warm_start(self, topic: str, topic_description: str = "") -> dict:
        """基于主题和已有描述自动生成热启动思维锚点"""
        resp = await self._client.post(
            "/api/session/generate-warm-start",
            json={"topic": topic, "topic_description": topic_description},
            timeout=60.0,
        )
        resp.raise_for_status()
        return resp.json()

    async def generate_eval_dimensions(self, topic: str, topic_description: str = "") -> dict:
        """基于主题和已有描述自动生成评分维度"""
        resp = await self._client.post(
            "/api/config/eval-dimensions/generate",
            json={"topic": topic, "topic_description": topic_description},
            timeout=60.0,
        )
        resp.raise_for_status()
        return resp.json()
