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
    ) -> None:
        self._model = model
        self._timeout = timeout
        self._logger = LLMCallLogger(log_path) if log_path else None
        # 将 api_key 存储为实例变量，而不是直接赋值给全局 dashscope.api_key
        self._api_key = api_key
        self._ws_hub = ws_hub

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
            token_usage = getattr(response, "usage", None)
            if token_usage is not None and not isinstance(token_usage, dict):
                if hasattr(token_usage, "__dict__"):
                    token_usage = {
                        k: v for k, v in token_usage.__dict__.items()
                        if not k.startswith("_")
                    }
                else:
                    token_usage = None

            if response.status_code != 200:
                error_msg = f"DashScope API error {response.status_code}: {response.message}"
                raise RuntimeError(error_msg)

            msg_obj = response.output.choices[0].message
            response_text = msg_obj.get("content","")
            raw_tool_calls = msg_obj.get("tool_calls", None)
            if raw_tool_calls:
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

            return response_text, tool_calls

        except Exception as e:
            if error_msg is None:
                error_msg = str(e)
            raise

        finally:
            elapsed_ms = round((time.time() - start_time) * 1000)

            messages_summary = []
            for msg in messages:
                role = msg.get("role", "")
                content = msg.get("content", "")
                # 保存全部信息，不再截断
                messages_summary.append({"role": role, "content": content})

            tool_calls_count = len(tool_calls) if tool_calls else 0
            record = {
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
                "tool_calls_count": tool_calls_count,
                "status_code": status_code,
                "request_id": request_id,
                "token_usage": token_usage,
                "elapsed_ms": elapsed_ms,
                "error": error_msg,
            }

            if self._logger:
                try:
                    await self._logger.log(record)
                except Exception as log_err:
                    logger.warning(f"Failed to write LLM log: {log_err}")

            # 通过 WebSocket 广播 LLM 调用记录，供前端调试页实时展示
            if self._ws_hub is not None:
                try:
                    await self._ws_hub.broadcast({"type": "llm_call", "data": record})
                except Exception as ws_err:
                    logger.warning(f"Failed to broadcast LLM call: {ws_err}")

            if error_msg:
                logger.error(
                    f"LLM call FAILED [{caller}] model={self._model} "
                    f"elapsed={elapsed_ms}ms error={error_msg}"
                )
            else:
                logger.info(
                    f"LLM call OK [{caller}] model={self._model} "
                    f"elapsed={elapsed_ms}ms tokens={token_usage} "
                    f"response_len={len(response_text)} tool_calls={tool_calls_count}"
                )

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

    async def _execute_tool_with_retry(
        self,
        tool_call: dict,
        tool_executor: Callable[[str, dict], str],
        caller: str,
        max_retries: int,
    ) -> dict:
        """执行单个 tool call，带重试，返回 tool 消息字典。"""
        tool_name = tool_call["function"]["name"]
        call_id = tool_call["id"]
        args_str = tool_call["function"]["arguments"]
        last_error = ""

        for attempt in range(1, max_retries + 1):
            try:
                args = json.loads(args_str) if isinstance(args_str, str) else args_str
                result = tool_executor(tool_name, args)
                return {"role": "tool", "content": result, "tool_call_id": call_id, "name": tool_name}
            except Exception as e:
                last_error = str(e)
                logger.warning(
                    f"Tool call FAILED [{caller}] tool={tool_name} attempt={attempt}/{max_retries} error={last_error}"
                )
                if attempt < max_retries:
                    await asyncio.sleep(0.5 * attempt)

        # 所有重试失败，返回错误信息作为 tool 结果，让 LLM 继续对话
        error_result = prompt_config.TOOL_ERROR_FAILED.format(
            tool_name=tool_name, max_retries=max_retries, last_error=last_error
        )
        return {"role": "tool", "content": error_result, "tool_call_id": call_id, "name": tool_name}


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
