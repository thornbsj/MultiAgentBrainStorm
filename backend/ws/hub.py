import asyncio
import json
import logging
from typing import Set

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """WebSocket连接管理器，支持多客户端广播"""

    def __init__(self) -> None:
        self._active: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._active.add(websocket)
        logger.info(f"WS connected, total={len(self._active)}")

    def disconnect(self, websocket: WebSocket) -> None:
        self._active.discard(websocket)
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

    @property
    def connection_count(self) -> int:
        return len(self._active)

    async def broadcast_phase_change(self, phase: str):
        """广播阶段切换事件"""
        await self.broadcast({
            "type": "phase_change",
            "data": {"phase": phase}
        })

    async def broadcast_vote_result(self, topic_id: str, votes_summary: dict):
        """广播投票结果事件"""
        await self.broadcast({
            "type": "vote_result",
            "data": {
                "topic_id": topic_id,
                "votes_summary": votes_summary
            }
        })

    async def broadcast_session_complete(self, final_verdicts: list, summary: str):
        """广播会话完成事件"""
        await self.broadcast({
            "type": "session_complete",
            "data": {
                "final_verdicts": final_verdicts,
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
