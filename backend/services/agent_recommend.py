"""Agent 推荐服务 — 根据主题推荐角色候选列表。

提供 :func:`recommend_agents` 独立函数以及从原 ``AgentGeneratorService.recommend``
中提取的 prompt 构建、结果校验、候选提取辅助函数。
"""

import logging
from typing import Any, Dict, List, Optional, Tuple

from config import prompt_config
from services._agent_gen_utils import RECOMMEND_PARAMS, retry_json_call
from services.llm_service import BaseLLMService

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prompt 构建
# ---------------------------------------------------------------------------

def build_recommend_prompts(
    topic: str,
    description: str,
    phase: str,
    count_min: int,
    count_max: int,
    eval_dimensions: Optional[List[Dict[str, str]]] = None,
) -> Tuple[str, str]:
    """构建角色推荐的 system prompt 和 base user prompt。

    返回 ``(system_prompt, base_user_prompt)``。
    """
    if phase == "conv":
        system_prompt = prompt_config.CONV_AGENT_RECOMMEND_SYSTEM
        base_user_prompt = prompt_config.CONV_AGENT_RECOMMEND_USER.format(
            topic=topic,
            description=description or "（无详细描述）",
            count_min=count_min,
            count_max=count_max,
        )
    else:
        system_prompt = prompt_config.AGENT_RECOMMEND_SYSTEM
        base_user_prompt = prompt_config.AGENT_RECOMMEND_USER.format(
            topic=topic,
            description=description or "（无详细描述）",
            count_min=count_min,
            count_max=count_max,
        )

    if phase == "conv" and eval_dimensions:
        base_user_prompt += _build_dimension_prompt(eval_dimensions)

    return system_prompt, base_user_prompt


def _build_dimension_prompt(eval_dimensions: List[Dict[str, str]]) -> str:
    """构建评估维度附加 prompt 文本。"""
    dim_list = "\n".join(
        f"- {d.get('label', d.get('key', '?'))} (key=\"{d.get('key', '')}\")："
        f"{d.get('description', '无描述')}"
        for d in eval_dimensions
    )
    return (
        f"\n\n【可选评估维度】\n{dim_list}\n\n"
        "【重要】请为每个角色选择 1-2 个该角色最擅长/最适合评估的维度，"
        "在每个角色的 \"eval_dimension_keys\" 字段中列出所选维度的 key 数组。\n"
        "选择原则：\n"
        "1. 选择与角色专业背景和人格特质最契合的维度\n"
        "2. 鼓励多个角色选择相同维度（重叠评估），减缓偏见漂移\n"
        "3. 确保每个维度至少被 1 个角色覆盖\n"
        "4. 只输出 key 字符串数组，如 [\"feasibility\", \"innovation\"]"
    )


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------

def make_recommend_validator(
    phase: str,
    count_min: int,
    count_max: int,
    eval_dimensions: Optional[List[Dict[str, str]]],
):
    """返回一个 ``(parsed) -> (ok, error)`` 校验函数，供重试循环使用。"""
    valid_dim_keys = {
        d.get("key") for d in (eval_dimensions or []) if d.get("key")
    }

    def validate(parsed: dict) -> Tuple[bool, Optional[str]]:
        items = parsed.get("candidates") if isinstance(parsed, dict) else None
        if not isinstance(items, list) or not items:
            return False, "输出缺少 candidates 数组"

        valid = _filter_valid_candidates(items, phase, eval_dimensions, valid_dim_keys)

        if len(valid) < count_min:
            return False, (
                f"候选数量不足（要求 {count_min}~{count_max}，实际 {len(valid)}）"
            )

        if phase == "conv" and eval_dimensions and valid_dim_keys:
            covered = set()
            for v in valid:
                covered.update(v.get("eval_dimension_keys", []))
            missing = valid_dim_keys - covered
            if missing:
                return False, f"维度覆盖不全，以下维度无角色负责：{sorted(missing)}"

        return True, None

    return validate


def _filter_valid_candidates(
    items: list,
    phase: str,
    eval_dimensions: Optional[List[Dict[str, str]]],
    valid_dim_keys: set,
) -> list:
    """从原始候选列表中筛选出结构合法的候选项。"""
    valid = []
    for it in items:
        if not isinstance(it, dict):
            continue
        if not isinstance(it.get("name"), str) or not isinstance(it.get("summary"), str):
            continue

        if phase == "conv" and eval_dimensions:
            keys = it.get("eval_dimension_keys")
            if not isinstance(keys, list) or len(keys) == 0:
                continue
            for k in keys:
                if not isinstance(k, str) or k not in valid_dim_keys:
                    break
            else:
                valid.append({
                    "name": it["name"].strip(),
                    "summary": it["summary"].strip(),
                    "eval_dimension_keys": keys,
                })
        else:
            valid.append({
                "name": it["name"].strip(),
                "summary": it["summary"].strip(),
            })
    return valid


# ---------------------------------------------------------------------------
# 结果提取
# ---------------------------------------------------------------------------

def extract_recommend_candidates(
    parsed: dict,
    phase: str,
    eval_dimensions: Optional[List[Dict[str, str]]],
    count_max: int,
) -> List[Dict[str, str]]:
    """从合法 JSON 结果中提取最终候选列表。"""
    if phase == "conv" and eval_dimensions:
        candidates = [
            {
                "name": it["name"].strip(),
                "summary": it["summary"].strip(),
                "eval_dimension_keys": it.get("eval_dimension_keys", []),
            }
            for it in parsed["candidates"]
            if isinstance(it, dict) and isinstance(it.get("name"), str)
        ]
    else:
        candidates = [
            {"name": it["name"].strip(), "summary": it["summary"].strip()}
            for it in parsed["candidates"]
            if (
                isinstance(it, dict)
                and isinstance(it.get("name"), str)
                and isinstance(it.get("summary"), str)
            )
        ]
    return candidates[:count_max]


# ---------------------------------------------------------------------------
# 主入口（执行阶段）
# ---------------------------------------------------------------------------

async def recommend_agents(
    llm: BaseLLMService,
    topic: str,
    description: str,
    phase: str = "div",
    count_min: int = 4,
    count_max: int = 6,
    max_retries: int = 3,
    eval_dimensions: Optional[List[Dict[str, str]]] = None,
) -> List[Dict[str, str]]:
    """根据主题推荐角色候选列表（执行阶段）。

    对于标准轮 (conv) phase，同时为每个角色分配评估维度。
    返回 ``[{"name": "...", "summary": "...", "eval_dimension_keys": [...]}]``（conv）
    或 ``[{"name": "...", "summary": "..."}]``（div）。
    """
    system_prompt, base_user_prompt = build_recommend_prompts(
        topic, description, phase, count_min, count_max, eval_dimensions,
    )
    validate = make_recommend_validator(phase, count_min, count_max, eval_dimensions)

    def messages_fn(last_error: str) -> list:
        user_prompt = base_user_prompt
        if last_error:
            user_prompt += f"\n\n【上一次输出解析失败，请修正后重新输出】\n{last_error}"
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    parsed = await retry_json_call(
        llm, messages_fn, RECOMMEND_PARAMS, validate,
        caller=f"agent_gen:recommend:{phase}",
        max_retries=max_retries,
        schema_hint=prompt_config.AGENT_GENERATE_JSON_SCHEMA_HINT,
    )

    candidates = extract_recommend_candidates(parsed, phase, eval_dimensions, count_max)
    logger.info(f"[AgentGen] recommend OK phase={phase} count={len(candidates)}")
    return candidates
