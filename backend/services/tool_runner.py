"""通用的 LLM Function Calling 执行器

处理 LLM tool call 的循环、重试、失败降级逻辑。
所有需要 Function Calling 的模块都应使用此类，而不是手动编写 tool loop。

核心行为：
1. LLM 返回 tool_calls → 执行工具 → 结果返回给 LLM → 循环
2. 单个工具调用失败时重试 max_tool_retries 次
3. 如果连续 max_tool_retries 次循环中所有 tool_call 都失败：
   - 用原始 messages 重新调用 LLM，但不传 tools（强制纯文本回复）
   - 最终返回的 messages 历史中不包含任何 tool 错误信息
4. 如果 LLM 返回纯文本（无 tool_calls），直接返回
"""

import asyncio
import inspect
import json
import logging
from typing import Any, Callable, List, Optional, Tuple, Union

from config import AppConfig, prompt_config
from models.agent import LLMParams

logger = logging.getLogger(__name__)

# 工具执行器类型：可以是同步或异步函数
ToolExecutor = Union[
    Callable[[str, dict], str],
    Callable[[str, dict], Any],  # async
]


class ToolCallRunner:
    """通用的工具调用执行器，处理 LLM tool call 的循环、重试、失败降级"""

    def __init__(
        self,
        llm_service,
        max_loops: int = 5,
        max_tool_retries: int = 3,
    ):
        """
        Args:
            llm_service: 具有 _call_api(messages, params, caller, tools) 方法的 LLM 服务
            max_loops: tool call 循环的最大迭代次数（防止无限循环）
            max_tool_retries: 连续失败循环次数上限，达到后降级为无工具纯文本对话
        """
        self.llm_service = llm_service
        self.max_loops = max_loops
        self.max_tool_retries = max_tool_retries

    async def run(
        self,
        messages: List[dict],
        params: LLMParams,
        tools: List[dict],
        tool_executor: ToolExecutor,
        caller: str = "",
        system_prompt_after_tools: Optional[str] = None,
    ) -> str:
        """
        执行 LLM + tool call 循环。

        Args:
            messages: 初始消息列表（仅含 user 指令，不含 system）
            params: LLM 调用参数
            tools: Function 定义列表（OpenAI tools 格式）
            tool_executor: 工具执行函数，接收 (tool_name, tool_args) 返回结果字符串。
                          可以是同步或异步函数。
            caller: 调用来源标识（用于日志追踪）
            system_prompt_after_tools: 工具调用完成后注入的系统提示词（不含 skills）。
                                      用于防止上下文漂移。

        Returns:
            最终生成的文本字符串
        """
        content, _ = await self.run_with_messages(
            messages, params, tools, tool_executor, caller, system_prompt_after_tools
        )
        return content

    async def run_with_messages(
        self,
        messages: List[dict],
        params: LLMParams,
        tools: List[dict],
        tool_executor: ToolExecutor,
        caller: str = "",
        system_prompt_after_tools: Optional[str] = None,
    ) -> Tuple[str, List[dict]]:
        """
        执行 LLM + tool call 循环，返回内容 + 消息历史。

        Args:
            messages: 初始消息列表（仅含 user 指令，不含 system）
            system_prompt_after_tools: 工具调用完成后注入的系统提示词（不含 skills）。
                                      如果为 None，则不注入任何系统提示词。

        Returns:
            (content, messages) — 最终回复内容和完整消息历史。
            如果触发了无工具降级，messages 为原始消息的副本（不含 tool 错误信息）。
        """
        original_messages = [dict(m) for m in messages]
        current_messages = list(messages)
        loop_count = 0
        consecutive_fail_loops = 0  # 连续全部失败的循环计数

        # 首次调用时，system 已通过 initial_system_messages 传入，这里不再处理
        while loop_count < self.max_loops:
            loop_count += 1
            content, tool_calls = await self.llm_service._call_api(
                current_messages,
                params,
                caller=f"{caller}:tool_loop_{loop_count}",
                tools=tools,
            )

            if not tool_calls:
                # LLM 返回纯文本，直接返回
                return content, current_messages

            # 构造 assistant 消息（携带 tool_calls）
            assistant_msg = {"role": "assistant", "content": content}
            assistant_msg["tool_calls"] = tool_calls
            current_messages.append(assistant_msg)

            # 并行执行所有 tool_calls
            tool_results, all_failed = await self._execute_all_tools(
                tool_calls, tool_executor, caller
            )

            if all_failed:
                consecutive_fail_loops += 1
                if consecutive_fail_loops >= self.max_tool_retries:
                    # 连续失败达到上限 → 降级为无工具纯文本对话
                    logger.warning(
                        f"ToolCallRunner [{caller}] {consecutive_fail_loops} consecutive "
                        f"loops all failed, falling back to no-tools response"
                    )
                    fallback_content, _ = await self.llm_service._call_api(
                        original_messages,
                        params,
                        caller=f"{caller}:fallback_no_tools",
                        tools=None,  # 不传 tools，强制纯文本回复
                    )
                    return fallback_content, list(original_messages)
            else:
                # 至少有一个工具调用成功，重置计数器
                consecutive_fail_loops = 0

            for result_msg in tool_results:
                current_messages.append(result_msg)

            # 注入系统提示词（不含 skills），防止上下文漂移
            if system_prompt_after_tools:
                current_messages.append({"role": "system", "content": system_prompt_after_tools})

        # 达到最大循环次数，返回最后一次 content
        logger.warning(f"ToolCallRunner [{caller}] reached max_loops={self.max_loops}")
        return content, current_messages

    async def _execute_all_tools(
        self,
        tool_calls: List[dict],
        tool_executor: ToolExecutor,
        caller: str,
    ) -> Tuple[List[dict], bool]:
        """
        并行执行所有 tool_calls。

        Returns:
            (tool_results, all_failed) — 工具结果列表 + 是否全部失败
        """
        tool_tasks = []
        for tc in tool_calls:
            tool_tasks.append(
                self._execute_single_tool_with_retry(tc, tool_executor, caller)
            )
        tool_results = await asyncio.gather(*tool_tasks)

        all_failed = all(
            self._is_error_result(r.get("content", "")) for r in tool_results
        )
        return list(tool_results), all_failed

    async def _execute_single_tool_with_retry(
        self,
        tool_call: dict,
        tool_executor: ToolExecutor,
        caller: str,
    ) -> dict:
        """执行单个 tool call，带重试，返回 tool 消息字典。"""
        tool_name = tool_call["function"]["name"]
        call_id = tool_call["id"]
        args_str = tool_call["function"]["arguments"]
        last_error = ""

        is_async = inspect.iscoroutinefunction(tool_executor)

        for attempt in range(1, self.max_tool_retries + 1):
            try:
                args = json.loads(args_str) if isinstance(args_str, str) else args_str
                if is_async:
                    result = await tool_executor(tool_name, args)
                else:
                    result = tool_executor(tool_name, args)
                return {
                    "role": "tool",
                    "content": result,
                    "tool_call_id": call_id,
                    "name": tool_name,
                }
            except Exception as e:
                last_error = str(e)
                logger.warning(
                    f"Tool call FAILED [{caller}] tool={tool_name} "
                    f"attempt={attempt}/{self.max_tool_retries} error={last_error}"
                )
                if attempt < self.max_tool_retries:
                    await asyncio.sleep(0.5 * attempt)

        # 所有重试失败，返回格式化的错误信息作为 tool 结果
        error_result = prompt_config.TOOL_ERROR_FAILED.format(
            tool_name=tool_name,
            max_retries=self.max_tool_retries,
            last_error=last_error,
        )
        return {
            "role": "tool",
            "content": error_result,
            "tool_call_id": call_id,
            "name": tool_name,
        }

    @staticmethod
    def _is_error_result(content: str) -> bool:
        """判断工具返回内容是否为错误信息"""
        return content.startswith("[Tool Error]") or content.startswith("[Error]")
