import asyncio
import json
import logging
from typing import Dict, Optional, Set

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """WebSocket连接管理器，支持多客户端广播"""

    def __init__(self) -> None:
        self._active: Set[WebSocket] = set()
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._missed: Dict[WebSocket, int] = {}

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._active.add(websocket)
        self._missed[websocket] = 0
        logger.info(f"WS connected, total={len(self._active)}")

    def disconnect(self, websocket: WebSocket) -> None:
        self._active.discard(websocket)
        self._missed.pop(websocket, None)
        logger.info(f"WS disconnected, total={len(self._active)}")

    async def broadcast(self, message: dict) -> None:
        """广播消息给所有连接的客户端，断开的连接自动清除"""
        if not self._active:
            return
        text = json.dumps(message, ensure_ascii=False)
        logger.debug(f"broadcasting {message.get('type')} to {len(self._active)} connections, text len={len(text)}")
        disconnected = set()
        for ws in list(self._active):
            try:
                await asyncio.wait_for(ws.send_text(text), timeout=5.0)
            except (Exception, asyncio.TimeoutError) as e:
                logger.warning(f"broadcast send failed for a connection: {e}")
                disconnected.add(ws)
        for ws in disconnected:
            self._active.discard(ws)

    async def send_to(self, websocket: WebSocket, message: dict) -> None:
        """发送消息给单个客户端"""
        text = json.dumps(message, ensure_ascii=False)
        await websocket.send_text(text)

    def start_heartbeat(self) -> None:
        """启动心跳定时任务"""
        if self._heartbeat_task is None or self._heartbeat_task.done():
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
            logger.info("WS heartbeat started")

    def stop_heartbeat(self) -> None:
        """停止心跳定时任务"""
        if self._heartbeat_task and not self._heartbeat_task.done():
            self._heartbeat_task.cancel()
            logger.info("WS heartbeat stopped")

    async def _heartbeat_loop(self) -> None:
        """定时广播 ping 并清理超时未回 pong 的连接"""
        from config import app_config
        interval = app_config.WS_HEARTBEAT_INTERVAL
        max_missed = 2
        try:
            while True:
                await asyncio.sleep(interval)
                if not self._active:
                    continue
                for ws in self._active:
                    if self._missed.get(ws, 0) >= max_missed:
                        continue
                    self._missed[ws] = self._missed.get(ws, 0) + 1
                ping_msg = json.dumps({"type": "ping"})
                stale = []
                for ws in list(self._active):
                    if self._missed.get(ws, 0) > max_missed:
                        stale.append(ws)
                        continue
                    try:
                        await asyncio.wait_for(ws.send_text(ping_msg), timeout=5.0)
                    except Exception:
                        stale.append(ws)
                for ws in stale:
                    self.disconnect(ws)
                    try:
                        await ws.close()
                    except Exception:
                        pass
                if stale:
                    logger.info(f"heartbeat removed {len(stale)} stale connections, remaining={len(self._active)}")
        except asyncio.CancelledError:
            pass

    def record_pong(self, websocket: WebSocket) -> None:
        """记录客户端 pong 回复，重置 missed 计数"""
        if websocket in self._active:
            self._missed[websocket] = 0

    @property
    def connection_count(self) -> int:
        return len(self._active)

    async def broadcast_phase_change(self, phase: str):
        """广播阶段切换事件"""
        await self.broadcast({
            "type": "phase_change",
            "data": {"phase": phase}
        })

    async def broadcast_session_complete(self, summary: str):
        """广播会话完成事件"""
        await self.broadcast({
            "type": "session_complete",
            "data": {
                "summary": summary
            }
        })

    async def broadcast_node_created(self, node_id: str, label: str, parent_ids: list, created_by: str,
                                      description: str = "", node_type: str = "subtopic"):
        """广播节点创建事件"""
        await self.broadcast({
            "type": "node_created",
            "data": {
                "node_id": node_id,
                "label": label,
                "parent_ids": parent_ids,
                "created_by": created_by,
                "description": description,
                "node_type": node_type
            }
        })

    async def broadcast_host_extracting(self, session_id: str):
        """广播主持人正在提炼节点的中间状态"""
        await self.broadcast({
            "type": "host_extracting",
            "data": {"status": "extracting", "message": "主持人正在分析发言并提炼观点..."}
        })

    async def broadcast_host_extract_done(self, session_id: str, node_count: int = 0):
        """广播主持人提炼完成"""
        await self.broadcast({
            "type": "host_extract_done",
            "data": {"status": "done", "node_count": node_count}
        })

    async def broadcast_topics_review(self, session_id: str, topics: list):
        """广播论点审查事件 — 发散轮结束后请求用户确认"""
        await self.broadcast({
            "type": "topics_review",
            "data": {
                "topics": topics,
                "message": "发散轮已完成，请审查论点后确认进入标准轮"
            }
        })

    async def broadcast_node_evaluated(self, node_id: str, eval_scores: dict, is_discarded: bool,
                                       eval_status: str = "completed", eval_completed_at: str = None):
        """广播节点评估完成事件，让前端实时更新节点颜色和状态"""
        await self.broadcast({
            "type": "node_evaluated",
            "data": {
                "node_id": node_id,
                "eval_scores": eval_scores,
                "is_discarded": is_discarded,
                "eval_status": eval_status,
                "eval_completed_at": eval_completed_at,
            }
        })

    async def broadcast_node_merged(self, node_id: str, label: str, original_content: str,
                                    reason: str, agent_abstractions: list):
        """广播主持人可复用性提炼完成事件，让前端实时更新节点标签"""
        await self.broadcast({
            "type": "node_merged",
            "data": {
                "node_id": node_id,
                "label": label,
                "original_content": original_content,
                "reason": reason,
                "agent_abstractions": agent_abstractions,
            }
        })


# 全局单例
manager = ConnectionManager()
