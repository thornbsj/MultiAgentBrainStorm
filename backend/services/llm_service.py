import asyncio
import json
import logging
import os
import time
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Callable, List, Optional, Tuple

import dashscope

from config import prompt_config
from models.agent import LLMParams

logger = logging.getLogger(__name__)
llm_file_logger = logging.getLogger("llm_calls")  # 专用文件日志，写入 llm_calls.log


class BaseLLMService(ABC):
    """LLM服务抽象基类，支持依赖注入替换为Mock"""

    @abstractmethod
    async def chat(
        self,
        messages: List[dict],
        params: LLMParams,
        caller: str = "",
    ) -> str:
        """
        调用LLM生成回复。
        messages: 消息列表，如 [{"role": "system", "content": "..."}, ...]
        params: LLM调用参数（temperature等）
        caller: 调用来源标识（如 "diverge_speak:ming"），用于日志追踪
        返回: 生成的文本字符串
        """
        ...

    @abstractmethod
    async def chat_with_tools(
        self,
        messages: List[dict],
        params: LLMParams,
        tools: List[dict],
        tool_executor: Callable[[str, dict], str],
        caller: str = "",
        max_tool_retries: int = 3,
    ) -> str:
        """
        调用LLM并支持Function Calling循环。

        messages: 消息列表
        params: LLM调用参数
        tools: Function定义列表（OpenAI tools格式）
        tool_executor: 工具执行函数，接收(tool_name, tool_args)返回结果字符串
        caller: 调用来源标识
        max_tool_retries: 每个tool call的最大重试次数
        返回: 最终生成的文本字符串
        """
        ...


class LLMCallLogger:
    """LLM调用日志记录器，以 JSONL 格式写入每次调用的完整信息"""

    def __init__(self, log_path: str) -> None:
        self._log_path = log_path
        self._lock = asyncio.Lock()
        os.makedirs(os.path.dirname(log_path), exist_ok=True)

    async def log(self, record: dict) -> None:
        line = json.dumps(record, ensure_ascii=False) + "\n"
        async with self._lock:
            with open(self._log_path, "a", encoding="utf-8") as f:
                f.write(line)


class DashScopeLLMService(BaseLLMService):
    """基于DashScope API的LLM服务，内置调用日志，支持Function Calling"""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: int = 60,
        log_path: Optional[str] = None,
        ws_hub: Optional[Any] = None,
        enable_explicit_cache: bool = False,
    ) -> None:
        self._model = model
        self._timeout = timeout
        self._logger = LLMCallLogger(log_path) if log_path else None
        # 将 api_key 存储为实例变量，而不是直接赋值给全局 dashscope.api_key
        self._api_key = api_key
        self._ws_hub = ws_hub
        self._enable_explicit_cache = enable_explicit_cache

    @staticmethod
    def _normalize_token_usage(token_usage) -> dict | None:
        """将 token_usage 统一为 dict 格式。"""
        if token_usage is None:
            return None
        if isinstance(token_usage, dict):
            return token_usage
        if hasattr(token_usage, "__dict__"):
            return {k: v for k, v in token_usage.__dict__.items() if not k.startswith("_")}
        return None

    @staticmethod
    def _inject_cache_control(messages: list) -> list:
        """在 messages 中注入 cache_control 标记以启用 DashScope 显式缓存。

        策略：在最后一条 system 消息的 content 末尾添加 ephemeral 缓存标记。
        DashScope 要求 content 为数组格式：[{"type": "text", "text": "...", "cache_control": {...}}]
        """
        result = [dict(msg) for msg in messages]
        last_sys_idx = -1
        for i in range(len(result) - 1, -1, -1):
            if result[i].get("role") == "system":
                last_sys_idx = i
                break

        if last_sys_idx < 0:
            return result

        msg = result[last_sys_idx]
        content = msg.get("content", "")

        if isinstance(content, list):
            msg["content"] = [dict(block) for block in content]
            if msg["content"]:
                last_block = msg["content"][-1]
                last_block["cache_control"] = {"type": "ephemeral"}
            else:
                msg["content"] = [{"type": "text", "text": "", "cache_control": {"type": "ephemeral"}}]
        else:
            msg["content"] = [{
                "type": "text",
                "text": str(content),
                "cache_control": {"type": "ephemeral"},
            }]

        return result

    @staticmethod
    def _parse_tool_calls_from_response(raw_tool_calls) -> list | None:
        """从原始 tool_calls 解析为标准列表格式。"""
        if not raw_tool_calls:
            return None
        tool_calls = []
        for tc in raw_tool_calls:
            tool_calls.append({
                "id": getattr(tc, "id", ""),
                "type": getattr(tc, "type", "function"),
                "function": {
                    "name": tc["function"].get("name", ""),
                    "arguments": tc["function"].get("arguments", ""),
                },
            })
        return tool_calls

    def _build_call_record(
        self, caller: str, params: LLMParams, messages: list,
        response_text: str, tool_calls, status_code, request_id,
        token_usage, elapsed_ms: int, error_msg: str | None,
        cache_info: dict | None = None,
    ) -> dict:
        """构建 LLM 调用日志记录。"""
        messages_summary = []
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, list):
                content = "\n".join(
                    block.get("text", "") if isinstance(block, dict) else str(block)
                    for block in content
                )
            messages_summary.append({"role": msg.get("role", ""), "content": content})
        return {
            "timestamp": datetime.now().isoformat(),
            "caller": caller,
            "model": self._model,
            "params": {
                "temperature": params.temperature,
                "top_p": params.top_p,
                "presence_penalty": params.presence_penalty,
                "frequency_penalty": params.frequency_penalty,
            },
            "messages_summary": messages_summary,
            "messages_count": len(messages),
            "response": response_text,
            "response_length": len(response_text),
            "tool_calls_count": len(tool_calls) if tool_calls else 0,
            "status_code": status_code,
            "request_id": request_id,
            "token_usage": token_usage,
            "cache_info": cache_info or {"cached_tokens": 0, "cache_creation_input_tokens": 0},
            "elapsed_ms": elapsed_ms,
            "error": error_msg,
        }

    async def _finalize_call(self, record: dict, caller: str, error_msg: str | None) -> None:
        """完成调用后的日志记录、WebSocket 广播和 logger 输出。"""
        if self._logger:
            try:
                await self._logger.log(record)
            except (OSError, IOError) as log_err:
                logger.warning(f"Failed to write LLM log: {log_err}")

        if self._ws_hub is not None:
            try:
                await self._ws_hub.broadcast({"type": "llm_call", "data": record})
            except (RuntimeError, ConnectionError, OSError) as ws_err:
                logger.warning(f"Failed to broadcast LLM call: {ws_err}")

        elapsed_ms = record["elapsed_ms"]
        # ── 写入 LLM 调用专用文件日志 ──
        if error_msg:
            llm_file_logger.error(
                f"[{caller}] model={self._model} elapsed={elapsed_ms}ms "
                f"status={record.get('status_code')} error={error_msg}"
            )
        else:
            cached = record.get("cache_info", {}).get("cached_tokens", 0)
            cache_str = f" cache_hit={cached}" if cached else ""
            llm_file_logger.info(
                f"[{caller}] model={self._model} elapsed={elapsed_ms}ms "
                f"tokens={record['token_usage']}{cache_str} "
                f"response_len={record['response_length']} "
                f"tool_calls={record['tool_calls_count']} "
                f"status={record.get('status_code')}"
            )
        # ── 控制台日志 ──
        if error_msg:
            logger.error(
                f"LLM call FAILED [{caller}] model={self._model} "
                f"elapsed={elapsed_ms}ms error={error_msg}"
            )
        else:
            cache_str = ""
            cached = record.get("cache_info", {}).get("cached_tokens", 0)
            if cached:
                cache_str = f" cache_hit={cached}"
            logger.info(
                f"LLM call OK [{caller}] model={self._model} "
                f"elapsed={elapsed_ms}ms tokens={record['token_usage']}"
                f"{cache_str} "
                f"response_len={record['response_length']} tool_calls={record['tool_calls_count']}"
            )

    async def _call_api(
        self,
        messages: List[dict],
        params: LLMParams,
        caller: str = "",
        tools: Optional[List[dict]] = None,
    ) -> Tuple[str, Optional[List[dict]]]:
        """
        调用 DashScope API，返回 (content, tool_calls)。
        每次调用都会记录日志。
        """
        start_time = time.time()
        error_msg = None
        response_text = ""
        tool_calls = None
        status_code = None
        request_id = None
        token_usage = None
        cache_info = {"cached_tokens": 0, "cache_creation_input_tokens": 0}

        if self._enable_explicit_cache:
            messages = self._inject_cache_control(messages)

        try:
            call_kwargs = {
                "model": self._model,
                "messages": messages,
                "temperature": params.temperature,
                "top_p": params.top_p,
                "result_format": "message",
                "enable_search": True,
                "api_key": self._api_key,
            }
            if tools is not None:
                call_kwargs["tools"] = tools

            response = await dashscope.AioGeneration.call(**call_kwargs)

            status_code = response.status_code
            request_id = getattr(response, "request_id", None)
            token_usage = self._normalize_token_usage(getattr(response, "usage", None))

            if token_usage and isinstance(token_usage, dict):
                details = token_usage.get("prompt_tokens_details")
                if isinstance(details, dict):
                    cache_info["cached_tokens"] = details.get("cached_tokens", 0)
                    cache_info["cache_creation_input_tokens"] = details.get("cache_creation_input_tokens", 0)

            if response.status_code != 200:
                error_msg = f"DashScope API error {response.status_code}: {response.message}"
                raise RuntimeError(error_msg)

            msg_obj = response.output.choices[0].message
            response_text = msg_obj.get("content", "")
            tool_calls = self._parse_tool_calls_from_response(msg_obj.get("tool_calls", None))

            return response_text, tool_calls

        except (RuntimeError, KeyError, AttributeError, ValueError, OSError) as e:
            if error_msg is None:
                error_msg = str(e)
            raise

        finally:
            elapsed_ms = round((time.time() - start_time) * 1000)
            record = self._build_call_record(
                caller, params, messages, response_text, tool_calls,
                status_code, request_id, token_usage, elapsed_ms, error_msg,
                cache_info,
            )
            await self._finalize_call(record, caller, error_msg)

    async def chat(
        self,
        messages: List[dict],
        params: LLMParams,
        caller: str = "",
    ) -> str:
        content, _ = await self._call_api(messages, params, caller)
        return content

    async def chat_with_tools(
        self,
        messages: List[dict],
        params: LLMParams,
        tools: List[dict],
        tool_executor: Callable[[str, dict], str],
        caller: str = "",
        max_tool_retries: int = 3,
        system_prompt_after_tools: Optional[str] = None,
    ) -> str:
        """
        支持 Function Calling 的交互循环。
        委托给 ToolCallRunner 处理通用的 tool call 循环、重试、失败降级逻辑。
        """
        from services.tool_runner import ToolCallRunner

        runner = ToolCallRunner(
            llm_service=self,
            max_loops=5,
            max_tool_retries=max_tool_retries,
        )
        return await runner.run(
            messages, params, tools, tool_executor, caller, system_prompt_after_tools
        )


class MockLLMService(BaseLLMService):
    """Mock LLM服务，用于测试"""

    def __init__(self, response: str = prompt_config.MOCK_DEFAULT_RESPONSE) -> None:
        self._response = response
        self.call_count = 0
        self.last_messages: List[dict] = []
        self.tool_calls_made: List[dict] = []

    async def chat(
        self,
        messages: List[dict],
        params: LLMParams,
        caller: str = "",
    ) -> str:
        self.call_count += 1
        self.last_messages = messages
        return self._response

    async def chat_with_tools(
        self,
        messages: List[dict],
        params: LLMParams,
        tools: List[dict],
        tool_executor: Callable[[str, dict], str],
        caller: str = "",
        max_tool_retries: int = 3,
    ) -> str:
        self.call_count += 1
        self.last_messages = messages
        return self._response
