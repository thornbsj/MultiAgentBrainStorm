import asyncio
import json
import os
from datetime import datetime
from typing import Optional


class LogService:
    """异步双日志写入服务，使用文件锁避免并发写入冲突"""

    def __init__(self, action_log_path: str, rejected_log_path: str, tool_calls_log_path: str = "") -> None:
        self._action_log_path = action_log_path
        self._rejected_log_path = rejected_log_path
        self._tool_calls_log_path = tool_calls_log_path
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

    async def read_action_log(self) -> list:
        """读取行动日志"""
        return await self._read_jsonl(self._action_log_path)

    async def read_llm_calls(self) -> list:
        """读取 LLM 调用日志"""
        # LLM 调用日志存储在 data/logs/llm_calls.jsonl
        llm_log_path = os.path.join(
            os.path.dirname(self._action_log_path),
            "llm_calls.jsonl"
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
