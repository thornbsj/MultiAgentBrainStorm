"""事件存储与查询"""

from collections import deque
from typing import List, Optional


class EventStore:
    """存储接收到的所有 WebSocket 事件，支持按类型和轮次查询"""

    def __init__(self, max_events: int = 5000):
        self._events: deque = deque(maxlen=max_events)
        self._llm_calls: deque = deque(maxlen=500)
        self._agent_actions: deque = deque(maxlen=500)
        self._current_round_events: List[dict] = []
        self._current_node_label: str = ""

    def append(self, event: dict) -> None:
        """添加事件到存储"""
        self._events.append(event)
        self._current_round_events.append(event)

        event_type = event.get("type", "")
        if event_type == "llm_call":
            self._llm_calls.append(event)
        elif event_type == "agent_action":
            self._agent_actions.append(event)
        elif event_type == "debug_step_pause":
            self._current_node_label = event.get("data", {}).get("label", "")

    def clear_round(self) -> None:
        """清空当前轮次事件缓存"""
        self._current_round_events.clear()

    @property
    def current_node_label(self) -> str:
        return self._current_node_label

    def get_current_round_llm_calls(self) -> List[dict]:
        """获取当前轮次的 LLM 调用事件"""
        return [e for e in self._current_round_events if e.get("type") == "llm_call"]

    def get_current_round_agent_actions(self) -> List[dict]:
        """获取当前轮次的 Agent 动作事件"""
        return [e for e in self._current_round_events if e.get("type") == "agent_action"]

    def get_last_llm_input(self, agent_id: str = "") -> Optional[dict]:
        """获取最近一次 LLM 调用的输入 messages"""
        calls = self.get_current_round_llm_calls()
        if agent_id:
            calls = [c for c in calls if agent_id.lower() in c.get("data", {}).get("caller", "").lower()]
        if not calls:
            # 回退到全局 llm_calls
            all_calls = list(self._llm_calls)
            if agent_id:
                all_calls = [c for c in all_calls if agent_id.lower() in c.get("data", {}).get("caller", "").lower()]
            return all_calls[-1] if all_calls else None
        return calls[-1]

    def get_last_llm_output(self, agent_id: str = "") -> Optional[dict]:
        """获取最近一次 LLM 调用的输出（同 get_last_llm_input，数据在同一事件中）"""
        return self.get_last_llm_input(agent_id)

    def get_llm_calls(self, limit: int = 5, agent_id: str = "") -> List[dict]:
        """获取最近的 LLM 调用记录"""
        calls = list(self._llm_calls)
        if agent_id:
            calls = [c for c in calls if agent_id.lower() in c.get("data", {}).get("caller", "").lower()]
        return calls[-limit:]

    def get_events_by_type(self, event_type: str, limit: int = 10) -> List[dict]:
        """按类型获取事件"""
        matched = [e for e in self._events if e.get("type") == event_type]
        return matched[-limit:]

    def get_recent_events(self, limit: int = 10) -> List[dict]:
        """获取最近的事件"""
        events = list(self._events)
        return events[-limit:]

    def get_token_summary(self) -> dict:
        """获取 Token 消耗汇总统计"""
        total_prompt = 0
        total_completion = 0
        total_tokens = 0
        total_cached = 0
        total_cache_creation = 0
        calls_count = 0

        for event in self._llm_calls:
            data = event.get("data", {})
            token_usage = data.get("token_usage", {})
            if token_usage:
                total_prompt += token_usage.get("input_tokens", token_usage.get("prompt_tokens", 0))
                total_completion += token_usage.get("output_tokens", token_usage.get("completion_tokens", 0))
                total_tokens += token_usage.get("total_tokens", 0)
                calls_count += 1

            cache_info = data.get("cache_info", {})
            total_cached += cache_info.get("cached_tokens", 0)
            total_cache_creation += cache_info.get("cache_creation_input_tokens", 0)

        return {
            "prompt_tokens": total_prompt,
            "completion_tokens": total_completion,
            "total_tokens": total_tokens,
            "cached_tokens": total_cached,
            "cache_creation_tokens": total_cache_creation,
            "llm_calls": calls_count
        }
