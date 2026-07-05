"""通用的 LLM Function Calling 执行器

处理 LLM tool call 的循环、失败降级逻辑。
所有需要 Function Calling 的模块都应使用此类，而不是手动编写 tool loop。

核心行为：
1. LLM 返回 tool_calls → 执行工具 → 结果返回给 LLM → 循环
2. 单个工具调用失败时（异常或软错误），立即将错误信息反馈给 AI
3. AI 在下一轮循环中看到错误并修正参数重新调用（reflective retry）
4. 如果连续 max_tool_retries 次循环中所有 tool_call 都失败：
   - 用当前消息历史（含错误上下文）重新调用 LLM，但不传 tools（强制纯文本回复）
5. 如果 LLM 返回纯文本（无 tool_calls），直接返回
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
    """通用的工具调用执行器，处理 LLM tool call 的循环、reflective retry、失败降级"""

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
            max_tool_retries: 连续失败循环次数上限，达到后降级为无工具纯文本对话。
                              AI 在每轮失败后都能看到错误并修正参数（reflective retry）。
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
            如果触发了无工具降级，messages 包含完整的工具调用和错误历史。
        """
        current_messages = list(messages)
        loop_count = 0
        consecutive_fail_loops = 0  # 连续全部失败的循环计数
        content = ""

        while loop_count < self.max_loops:
            loop_count += 1
            content, tool_calls = await self.llm_service._call_api(
                current_messages,
                params,
                caller=f"{caller}:tool_loop_{loop_count}",
                tools=tools,
            )

            if not tool_calls:
                return content, current_messages

            assistant_msg = {"role": "assistant", "content": content}
            assistant_msg["tool_calls"] = tool_calls
            current_messages.append(assistant_msg)

            tool_results, all_failed = await self._execute_all_tools(
                tool_calls, tool_executor, caller
            )

            if all_failed:
                consecutive_fail_loops += 1
                fallback = await self._try_failure_fallback(
                    consecutive_fail_loops, current_messages, params, caller,
                )
                if fallback is not None:
                    return fallback, current_messages
            else:
                consecutive_fail_loops = 0

            for result_msg in tool_results:
                current_messages.append(result_msg)

            self._inject_guidance_messages(
                current_messages, tool_results, system_prompt_after_tools,
            )

        logger.warning(f"ToolCallRunner [{caller}] reached max_loops={self.max_loops}")
        return content, current_messages

    async def _try_failure_fallback(
        self,
        consecutive_fail_loops: int,
        current_messages: List[dict],
        params: LLMParams,
        caller: str,
    ) -> Optional[str]:
        """If consecutive failures reach the limit, call LLM without tools as fallback.

        Returns the fallback content string if triggered, or None if not yet at the limit.
        """
        if consecutive_fail_loops < self.max_tool_retries:
            return None
        logger.warning(
            f"ToolCallRunner [{caller}] {consecutive_fail_loops} consecutive "
            f"loops all failed, falling back to no-tools response "
            f"(preserving error context)"
        )
        fallback_content, _ = await self.llm_service._call_api(
            current_messages,
            params,
            caller=f"{caller}:fallback_no_tools",
            tools=None,
        )
        return fallback_content

    def _inject_guidance_messages(
        self,
        current_messages: List[dict],
        tool_results: List[dict],
        system_prompt_after_tools: Optional[str],
    ) -> None:
        """Append error-guidance and system-prompt messages to the conversation history."""
        failed_tools = [
            r for r in tool_results
            if self._is_error_result(r.get("content", ""))
        ]
        if failed_tools:
            guidance_parts = []
            for ft in failed_tools:
                error_summary = self._extract_error_summary(ft.get("content", ""))
                guidance_parts.append(
                    prompt_config.TOOL_ERROR_GUIDANCE.format(
                        tool_name=ft.get("name", "unknown"),
                        error_summary=error_summary,
                    )
                )
            current_messages.append({
                "role": "system",
                "content": "\n".join(guidance_parts),
            })

        if system_prompt_after_tools:
            current_messages.append({"role": "system", "content": system_prompt_after_tools})

    async def _execute_all_tools(
        self,
        tool_calls: List[dict],
        tool_executor: ToolExecutor,
        caller: str,
    ) -> Tuple[List[dict], bool]:
        """
        并行执行所有 tool_calls（不盲目重试，失败立即返回错误信息给 AI）。

        Returns:
            (tool_results, all_failed) — 工具结果列表 + 是否全部失败
            失败包括：异常导致的硬错误 + 工具返回 status:error 的软错误
        """
        tool_tasks = []
        for tc in tool_calls:
            tool_tasks.append(
                self._execute_single_tool(tc, tool_executor, caller)
            )
        tool_results = await asyncio.gather(*tool_tasks)

        all_failed = all(
            self._is_error_result(r.get("content", "")) for r in tool_results
        )
        return list(tool_results), all_failed

    async def _execute_single_tool(
        self,
        tool_call: dict,
        tool_executor: ToolExecutor,
        caller: str,
    ) -> dict:
        """执行单个 tool call，不盲目重试，失败立即返回错误信息供 AI 修正。"""
        tool_name = tool_call["function"]["name"]
        call_id = tool_call["id"]
        args_str = tool_call["function"]["arguments"]

        is_async = inspect.iscoroutinefunction(tool_executor)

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
            error_msg = str(e)
            logger.warning(
                f"Tool call FAILED [{caller}] tool={tool_name} error={error_msg}"
            )
            error_result = prompt_config.TOOL_ERROR_FAILED.format(
                tool_name=tool_name, last_error=error_msg,
            )
            return {
                "role": "tool",
                "content": error_result,
                "tool_call_id": call_id,
                "name": tool_name,
            }

    @staticmethod
    def _is_error_result(content: str) -> bool:
        """判断工具返回内容是否为错误信息（硬错误或软错误）"""
        if content.startswith("[Tool Error]") or content.startswith("[Error]"):
            return True
        # 软错误：工具返回 {"status": "error", ...} 的 JSON
        stripped = content.strip()
        if stripped.startswith("{") and '"status"' in stripped[:50]:
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict) and parsed.get("status") == "error":
                    return True
            except (json.JSONDecodeError, ValueError):
                pass
        return False

    @staticmethod
    def _is_soft_error(content: str) -> bool:
        """判断工具返回内容是否为软错误（JSON 格式的 status:error）"""
        stripped = content.strip()
        if not stripped.startswith("{"):
            return False
        try:
            parsed = json.loads(stripped)
            return isinstance(parsed, dict) and parsed.get("status") == "error"
        except (json.JSONDecodeError, ValueError):
            return False

    @staticmethod
    def _extract_error_summary(content: str, max_len: int = 200) -> str:
        """从工具返回内容中提取错误摘要，用于注入引导消息"""
        stripped = content.strip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    msg = parsed.get("message", "")
                    if msg:
                        return msg[:max_len]
            except (json.JSONDecodeError, ValueError):
                pass
        # 硬错误：截断返回
        return content[:max_len]
