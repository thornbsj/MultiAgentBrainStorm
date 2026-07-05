"""Agent 智能生成服务 — 根据主题推荐角色候选并为其生成完整 Skill 文件。

本模块是主入口，组合 :mod:`agent_recommend` 和 :mod:`skill_generator` 两个子模块。
对外仅暴露 :class:`AgentGeneratorService` 类，保持原有 import 路径不变。
"""

import logging
from typing import Any, Dict, List, Optional

from config import prompt_config
from services._agent_gen_utils import RECOMMEND_PARAMS, retry_text_call
from services.agent_recommend import recommend_agents
from services.llm_service import BaseLLMService
from services.skill_generator import generate_skills as _generate_skills

logger = logging.getLogger(__name__)


class AgentGeneratorService:
    """负责角色推荐（Step 1）和 Skill 生成（Step 2）"""

    def __init__(
        self, llm_service: BaseLLMService, ws_hub: Optional[Any] = None,
    ) -> None:
        self._llm = llm_service
        self._ws_hub = ws_hub

    # ─── Step 1：角色推荐 ────────────────────────────────────────────────────

    async def recommend(
        self,
        topic: str,
        description: str,
        phase: str = "div",
        count_min: int = 4,
        count_max: int = 6,
        max_retries: int = 3,
        eval_dimensions: Optional[List[Dict[str, str]]] = None,
    ) -> List[Dict[str, str]]:
        """根据主题 + 描述推荐角色候选列表。

        对于标准轮 (conv) phase，同时为每个角色分配评估维度。
        返回 ``[{"name": "...", "summary": "...", "eval_dimension_keys": [...]}]``（conv）
        或 ``[{"name": "...", "summary": "..."}]``（div）。
        """
        return await recommend_agents(
            self._llm, topic, description, phase,
            count_min, count_max, max_retries, eval_dimensions,
        )

    # ─── Step 2：Skill 生成 ──────────────────────────────────────────────────

    async def generate_skills(
        self,
        confirmed_agents: List[Dict[str, str]],
        topic: str,
        description: str,
        phase: str = "div",
        max_retries: int = 3,
        on_progress: Optional[Any] = None,
        eval_dimensions: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        """为已确认角色生成完整 Skill 文件并写入 ``config/agents_{phase}/``。"""
        return await _generate_skills(
            self._llm, confirmed_agents, topic, description,
            phase, max_retries, on_progress, eval_dimensions,
        )

    # ─── 进度广播 ────────────────────────────────────────────────────────────

    async def broadcast_progress(
        self, agent_id: str, status: str, phase: str, error: str = "",
    ) -> None:
        """通过 WebSocket 广播单个 Agent 的生成进度。"""
        if self._ws_hub is None:
            return
        try:
            await self._ws_hub.broadcast({
                "type": "agent_generation_progress",
                "data": {
                    "agent_id": agent_id,
                    "status": status,
                    "phase": phase,
                    "error": error,
                },
            })
        except (ConnectionError, OSError, RuntimeError) as e:
            logger.warning(f"[AgentGen] broadcast progress failed: {e}")

    # ─── 自动生成：主题描述 ──────────────────────────────────────────────────

    async def generate_topic_description(
        self, topic: str, max_retries: int = 3,
    ) -> str:
        """基于主题自动生成详细描述。"""
        system_prompt = prompt_config.TOPIC_DESC_GEN_SYSTEM
        base_user_prompt = prompt_config.TOPIC_DESC_GEN_USER.format(topic=topic)

        def messages_fn(last_error: str) -> list:
            user_prompt = base_user_prompt
            if last_error:
                user_prompt += f"\n\n【上一次生成失败，请修正后重新输出】\n{last_error}"
            return [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]

        def validate(text: str):
            if len(text) < 20:
                return False, f"输出内容过短（{len(text)}字），请生成更详细的描述"
            return True, None

        result = await retry_text_call(
            self._llm, messages_fn, RECOMMEND_PARAMS, validate,
            caller="auto_gen:topic_desc", max_retries=max_retries,
        )
        logger.info(f"[AutoGen] topic_desc OK len={len(result)}")
        return result

    # ─── 自动生成：热启动思维锚点 ────────────────────────────────────────────

    async def generate_warm_start(
        self, topic: str, topic_description: str = "", max_retries: int = 3,
    ) -> str:
        """基于主题和已有描述自动生成热启动思维锚点。"""
        system_prompt = prompt_config.WARM_START_GEN_SYSTEM
        base_user_prompt = prompt_config.WARM_START_GEN_USER.format(
            topic=topic,
            description=topic_description or "（无详细描述）",
        )

        def messages_fn(last_error: str) -> list:
            user_prompt = base_user_prompt
            if last_error:
                user_prompt += f"\n\n【上一次生成失败，请修正后重新输出】\n{last_error}"
            return [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]

        def validate(text: str):
            if len(text) < 20:
                return False, f"输出内容过短（{len(text)}字），请生成更详细的锚点"
            return True, None

        result = await retry_text_call(
            self._llm, messages_fn, RECOMMEND_PARAMS, validate,
            caller="auto_gen:warm_start", max_retries=max_retries,
        )
        logger.info(f"[AutoGen] warm_start OK len={len(result)}")
        return result

    # ─── 自动生成：评分维度 ──────────────────────────────────────────────────

    async def generate_eval_dimensions(
        self, topic: str, topic_description: str = "", max_retries: int = 3,
    ) -> list:
        """基于主题和已有描述自动生成评分维度。返回 EvalDimension 对象列表。"""
        from models.session import EvalDimension

        system_prompt = prompt_config.EVAL_DIMENSIONS_GEN_SYSTEM
        base_user_prompt = prompt_config.EVAL_DIMENSIONS_GEN_USER.format(
            topic=topic,
            description=topic_description or "（无详细描述）",
        )

        valid_dims: list = []

        def messages_fn(last_error: str) -> list:
            user_prompt = base_user_prompt
            if last_error:
                user_prompt += f"\n\n【上一次输出解析失败，请修正后重新输出】\n{last_error}"
            return [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]

        def validate(parsed: dict):
            nonlocal valid_dims
            items = parsed.get("dimensions") if isinstance(parsed, dict) else None
            if not isinstance(items, list) or not items:
                return False, "输出缺少 dimensions 数组"
            valid = []
            for it in items:
                if not isinstance(it, dict):
                    continue
                try:
                    dim = EvalDimension(
                        key=it.get("key", "").strip(),
                        label=it.get("label", "").strip(),
                        description=it.get("description", "").strip(),
                        threshold=float(it.get("threshold", 2.0)),
                    )
                    if dim.key and dim.label:
                        valid.append(dim)
                except (ValueError, TypeError, KeyError) as e:
                    return False, f"维度格式错误: {e}"
            if len(valid) < 2:
                return False, f"有效维度不足（至少需要 2 个，实际 {len(valid)} 个）"
            valid_dims = valid
            return True, None

        from services._agent_gen_utils import retry_json_call

        await retry_json_call(
            self._llm, messages_fn, RECOMMEND_PARAMS, validate,
            caller="auto_gen:eval_dims",
            max_retries=max_retries,
            schema_hint=prompt_config.AUTO_GENERATE_JSON_SCHEMA_HINT,
        )
        logger.info(f"[AutoGen] eval_dims OK count={len(valid_dims)}")
        return valid_dims
