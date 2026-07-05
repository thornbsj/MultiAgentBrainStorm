import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

# 模块级会话偏移量，供跨实例共享（save_snapshot 创建的新 LogService 实例也能读取）
_session_log_offsets: dict = {}


def get_session_log_offsets() -> dict:
    """获取当前会话的日志起始偏移量（供快照保存使用）"""
    return _session_log_offsets.copy()


def set_session_log_offsets(offsets: dict) -> None:
    """设置会话日志起始偏移量（由会话启动时调用）"""
    global _session_log_offsets
    _session_log_offsets = offsets.copy()
    logger.info(f"[LogService] 记录会话起始偏移量: {_session_log_offsets}")


def read_jsonl_from_offset(path: str, start_line: int) -> list:
    """从指定行号开始读取 JSONL 文件（跳过前 start_line 行）"""
    if not os.path.exists(path):
        return []
    records = []
    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i < start_line:
                continue
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return records


class LogService:
    """异步双日志写入服务，使用文件锁避免并发写入冲突"""

    def __init__(self, action_log_path: str, rejected_log_path: str, tool_calls_log_path: str = "", llm_log_path: str = "") -> None:
        self._action_log_path = action_log_path
        self._rejected_log_path = rejected_log_path
        self._tool_calls_log_path = tool_calls_log_path
        self._llm_log_path = llm_log_path  # 显式传入 LLM 日志路径，用于快照隔离
        self._lock = asyncio.Lock()
        os.makedirs(os.path.dirname(action_log_path), exist_ok=True)
        os.makedirs(os.path.dirname(rejected_log_path), exist_ok=True)
        if tool_calls_log_path:
            os.makedirs(os.path.dirname(tool_calls_log_path), exist_ok=True)

    async def log_action(
        self,
        agent_id: str,
        action: str,
        content: str,
        round: int,
        graph_changed: bool = False,
        graph_change: Optional[dict] = None,
    ) -> None:
        """记录Agent行动日志（action_log.jsonl）"""
        record = {
            "timestamp": datetime.now().isoformat(),
            "agent_id": agent_id,
            "action": action,
            "content": content,
            "round": round,
            "graph_changed": graph_changed,
        }
        if graph_changed and graph_change:
            record["graph_change"] = graph_change

        await self._append_jsonl(self._action_log_path, record)

    async def log_rejected(
        self,
        round: int,
        rejected_conclusion: str,
        votes_received: int,
        winning_conclusion: str,
    ) -> None:
        """记录被否决的想法（rejected_ideas_log.jsonl）"""
        record = {
            "timestamp": datetime.now().isoformat(),
            "round": round,
            "rejected_conclusion": rejected_conclusion,
            "votes_received": votes_received,
            "winning_conclusion": winning_conclusion,
        }
        await self._append_jsonl(self._rejected_log_path, record)

    async def append_tool_call_log(
        self,
        tool_name: str,
        input_params: dict,
        output_result: str,
        caller: str = "host",
        session_id: str = "",
    ) -> None:
        """记录工具函数调用日志（tool_calls.jsonl）"""
        record = {
            "timestamp": datetime.now().isoformat(),
            "session_id": session_id,
            "caller": caller,
            "tool_name": tool_name,
            "input": input_params,
            "output": output_result,
        }
        if self._tool_calls_log_path:
            await self._append_jsonl(self._tool_calls_log_path, record)

    async def _append_jsonl(self, path: str, record: dict) -> None:
        """线程安全地追加一行JSON到文件"""
        line = json.dumps(record, ensure_ascii=False) + "\n"
        async with self._lock:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)

    def record_session_start(self) -> None:
        """记录会话开始时各日志文件的行数偏移量，用于后续快照时只读取本次会话的日志"""
        offsets = {
            "action_log": self._count_lines(self._action_log_path),
            "llm_calls": self._count_lines(
                self._llm_log_path or os.path.join(
                    os.path.dirname(self._action_log_path), "llm_calls.jsonl"
                )
            ),
            "tool_calls": self._count_lines(self._tool_calls_log_path) if self._tool_calls_log_path else 0,
        }
        set_session_log_offsets(offsets)

    @staticmethod
    def _count_lines(path: str) -> int:
        """计算文件行数，文件不存在返回 0"""
        if not os.path.exists(path):
            return 0
        with open(path, "r", encoding="utf-8") as f:
            return sum(1 for _ in f)

    async def read_action_log(self) -> list:
        """读取行动日志"""
        return await self._read_jsonl(self._action_log_path)

    async def read_llm_calls(self) -> list:
        """读取 LLM 调用日志"""
        # LLM 调用日志存储在 data/logs/llm_calls.jsonl
        llm_log_path = (
            self._llm_log_path
            or os.path.join(os.path.dirname(self._action_log_path), "llm_calls.jsonl")
        )
        return await self._read_jsonl(llm_log_path)

    async def _read_jsonl(self, path: str) -> list:
        """读取 JSONL 文件"""
        if not os.path.exists(path):
            return []
        records = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return records
