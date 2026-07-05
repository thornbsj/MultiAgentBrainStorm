"""Skill 生成服务 — 为已确认角色生成完整 Skill 文件并写入磁盘。

提供 :func:`generate_skills` 独立函数以及 prompt 构建、校验、单个 Agent
生成等辅助函数。写盘 / 校验工具位于 :mod:`_agent_gen_utils` 与
:mod:`skill_verification`。
"""

import asyncio
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from config import app_config, prompt_config
from loaders.config_loader import backup_agents_dir, clear_agents_dir
from services._agent_gen_utils import (
    SKILL_WRITER_PARAMS,
    allocate_agent_ids,
    apply_conv_dimension_validation,
    build_retry_tasks,
    collect_results,
    retry_json_call,
    retry_text_call,
    write_conv_agent_to_disk,
    write_div_agent_to_disk,
)
from services.llm_service import BaseLLMService
from services.skill_verification import verify_agent_on_disk

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prompt 构建
# ---------------------------------------------------------------------------

def build_skill_prompts(
    agent_info: Dict[str, str], topic: str, description: str,
) -> Tuple[str, str]:
    """构建发散轮 SKILL_WRITER 的 system / user prompt。"""
    text = f"- 角色名称：{agent_info['name']}\n- 角色简介：{agent_info['summary']}"
    system_prompt = prompt_config.SKILL_WRITER_SYSTEM
    base_user_prompt = prompt_config.SKILL_WRITER_USER.format(
        topic=topic,
        description=description or "（无详细描述）",
        agents_list=text,
    )
    return system_prompt, base_user_prompt


# ---------------------------------------------------------------------------
# 校验工具
# ---------------------------------------------------------------------------

def validate_skill_filename(filename: str) -> Tuple[bool, str]:
    """校验 skill 文件名合法性（路径穿越 / 保留名 / 字符白名单）。"""
    name = filename.strip()
    if not name:
        return False, "filename 为空"
    stem = name[:-3] if name.lower().endswith(".md") else name
    if not stem:
        return False, "filename 去掉 .md 后为空"
    if any(sep in name for sep in ("/", "\\", "..")):
        return False, f"filename 包含非法路径字符：{filename!r}"
    if name in (".", ".."):
        return False, f"filename 为保留名：{filename!r}"
    if not re.fullmatch(r"[a-z0-9_\-]+", stem):
        return False, (
            f"filename '{filename}' 含非法字符；仅允许 a-z 0-9 _ -（小写）加 .md 后缀，"
            "例如 emotional_response_mapping.md"
        )
    win_reserved = {
        "con", "prn", "aux", "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
    if stem.lower() in win_reserved:
        return False, f"filename stem '{stem}' 是 Windows 保留设备名，请更换"
    return True, ""


def validate_skill_json(parsed: Any) -> Tuple[bool, Optional[str]]:
    """验证 Skill JSON 结构 + 语义合法性。"""
    if not isinstance(parsed, dict):
        return False, "输出不是 JSON 对象"
    personality = parsed.get("personality")
    if not isinstance(personality, str) or not personality.strip():
        return False, "缺少 personality 字符串"
    if "\x00" in personality:
        return False, "personality 含非法 NUL 字节"
    skills = parsed.get("skills")
    if not isinstance(skills, list) or len(skills) < 1:
        return False, "skills 数组不能为空"
    seen_filenames: set = set()
    for i, s in enumerate(skills):
        ok, err = _validate_single_skill_entry(s, i, seen_filenames)
        if not ok:
            return False, err
    return True, None


def _validate_single_skill_entry(
    s: Any, i: int, seen_filenames: set,
) -> Tuple[bool, Optional[str]]:
    """校验单个 skill 条目的结构合法性。"""
    if not isinstance(s, dict):
        return False, f"skills[{i}] 必须是对象"
    filename = s.get("filename")
    if not isinstance(filename, str) or not filename.strip():
        return False, f"skills[{i}].filename 缺失或为空"
    ok, err = validate_skill_filename(filename)
    if not ok:
        return False, f"skills[{i}].{err}"
    norm_name = filename.strip().lower()
    if norm_name in seen_filenames:
        return False, f"skills[{i}].filename '{filename}' 与前面某个 skill 重名，请改名去重"
    seen_filenames.add(norm_name)
    content = s.get("content")
    if not isinstance(content, str) or not content.strip():
        return False, f"skills[{i}].content 缺失或为空"
    if "\x00" in content:
        return False, f"skills[{i}].content 含非法 NUL 字节"
    for opt_field in ("trigger", "purpose"):
        v = s.get(opt_field)
        if v is not None and not isinstance(v, str):
            return False, f"skills[{i}].{opt_field} 必须是字符串或 null"
    return True, None


def validate_personality_json(parsed: Any) -> Tuple[bool, Optional[str]]:
    """验证 personality JSON 结构 + 语义合法性。"""
    if not isinstance(parsed, dict):
        return False, "输出不是 JSON 对象"
    personality = parsed.get("personality")
    if not isinstance(personality, str) or not personality.strip():
        return False, "缺少 personality 字符串"
    if "\x00" in personality:
        return False, "personality 含非法 NUL 字节"
    return True, None


# ---------------------------------------------------------------------------
# 单个 Agent 生成
# ---------------------------------------------------------------------------

async def generate_single_agent(
    llm: BaseLLMService,
    agent_id: str,
    agent_info: Dict[str, str],
    topic: str,
    description: str,
    max_retries: int,
) -> Dict[str, Any]:
    """为发散轮 Agent 调用 LLM 生成 JSON 并写入磁盘。"""
    system_prompt, base_user_prompt = build_skill_prompts(
        agent_info, topic, description,
    )

    def messages_fn(last_error: str) -> list:
        user_prompt = base_user_prompt
        if last_error:
            user_prompt += f"\n\n【上一次输出解析失败，请修正后重新输出】\n{last_error}"
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    try:
        parsed = await retry_json_call(
            llm, messages_fn, SKILL_WRITER_PARAMS, validate_skill_json,
            caller=f"agent_gen:skill:{agent_id}",
            max_retries=max_retries,
            schema_hint=prompt_config.AGENT_GENERATE_JSON_SCHEMA_HINT,
        )
    except RuntimeError as e:
        return {"error": str(e)}

    try:
        skills_count = write_div_agent_to_disk(
            agent_id, agent_info, parsed, "发散轮",
        )
        logger.info(f"[AgentGen] wrote agent {agent_id} with {skills_count} skills")
        return {"agent_id": agent_id, "skills_count": skills_count}
    except OSError as e:
        logger.exception(f"[AgentGen] failed to write {agent_id}")
        return {"error": f"写入文件失败: {e}"}


async def generate_single_conv_agent(
    llm: BaseLLMService,
    agent_id: str,
    agent_info: Dict[str, str],
    topic: str,
    description: str,
    assigned_dim_keys: List[str],
    all_dims: List[Dict[str, str]],
    max_retries: int,
) -> Dict[str, Any]:
    """为标准轮 Agent 生成 personality + personal_content 并写入磁盘。"""
    try:
        personality = await generate_conv_personality(
            llm, agent_id, agent_info, topic, description,
            assigned_dim_keys, all_dims, max_retries,
        )
    except RuntimeError as e:
        return {"error": str(e)}

    try:
        personal_content = await generate_personal_content(
            llm, agent_id, agent_info, topic, description,
            personality, assigned_dim_keys, all_dims, max_retries,
        )
    except RuntimeError as e:
        return {"error": str(e)}

    try:
        written_dim_keys = write_conv_agent_to_disk(
            agent_id, agent_info, personality, assigned_dim_keys, personal_content,
        )
        logger.info(
            f"[AgentGen] wrote conv agent {agent_id} "
            f"with {len(written_dim_keys)} dimensions (pre-assigned)"
        )
        return {"agent_id": agent_id, "dimensions": written_dim_keys}
    except OSError as e:
        logger.exception(f"[AgentGen] failed to write conv agent {agent_id}")
        return {"error": f"写入文件失败: {e}"}


# ---------------------------------------------------------------------------
# 标准轮子步骤
# ---------------------------------------------------------------------------

async def generate_conv_personality(
    llm: BaseLLMService,
    agent_id: str,
    agent_info: Dict[str, str],
    topic: str,
    description: str,
    assigned_dim_keys: List[str],
    all_dims: List[Dict[str, str]],
    max_retries: int,
) -> str:
    """生成标准轮 Agent 的 personality。"""
    system_prompt = prompt_config.CONV_PERSONALITY_WRITER_SYSTEM
    base_user_prompt = prompt_config.CONV_PERSONALITY_WRITER_USER.format(
        topic=topic,
        description=description or "（无详细描述）",
        name=agent_info["name"],
        summary=agent_info.get("summary", ""),
    )

    if assigned_dim_keys and all_dims:
        dim_map = {d.get("key"): d for d in all_dims if d.get("key")}
        dim_labels = "、".join(
            dim_map[k].get("label", k) for k in assigned_dim_keys if k in dim_map
        )
        if dim_labels:
            base_user_prompt += (
                f"\n\n【该角色将负责评估以下维度】\n{dim_labels}\n"
                "请让人格特质体现对这些评估领域的专业敏感度和判断力。"
            )

    def messages_fn(last_error: str) -> list:
        user_prompt = base_user_prompt
        if last_error:
            user_prompt += f"\n\n【上一次输出解析失败，请修正后重新输出】\n{last_error}"
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    parsed = await retry_json_call(
        llm, messages_fn, SKILL_WRITER_PARAMS, validate_personality_json,
        caller=f"agent_gen:conv_personality:{agent_id}",
        max_retries=max_retries,
        schema_hint=prompt_config.AGENT_GENERATE_JSON_SCHEMA_HINT,
    )
    return parsed["personality"].strip()


async def generate_personal_content(
    llm: BaseLLMService,
    agent_id: str,
    agent_info: Dict[str, str],
    topic: str,
    description: str,
    personality: str,
    dim_keys: List[str],
    all_dims: List[Dict[str, str]],
    max_retries: int,
) -> str:
    """生成标准轮 Agent 的 ``personal_content.md``。"""
    dim_map = {d.get("key"): d for d in all_dims if d.get("key")}
    assigned_dims = [dim_map[k] for k in dim_keys if k in dim_map]
    dim_details = (
        "\n".join(
            f"- {d.get('label', d.get('key', '?'))}({d.get('key', '')})："
            f"{d.get('description', '无描述')}"
            for d in assigned_dims
        )
        if assigned_dims
        else "（未分配特定维度，使用全部维度）"
    )

    pc_system = prompt_config.CONV_PERSONAL_CONTENT_WRITER_SYSTEM
    pc_user = prompt_config.CONV_PERSONAL_CONTENT_WRITER_USER.format(
        topic=topic,
        description=description or "（无详细描述）",
        name=agent_info["name"],
        personality=personality,
        dimension_details=dim_details,
    )

    def pc_messages_fn(_last_error: str) -> list:
        return [
            {"role": "system", "content": pc_system},
            {"role": "user", "content": pc_user},
        ]

    def pc_validate(text: str) -> Tuple[bool, Optional[str]]:
        if not text or len(text) <= 50:
            return False, f"personal_content 内容过短（{len(text)}字），请重新生成"
        return True, None

    return await retry_text_call(
        llm, pc_messages_fn, SKILL_WRITER_PARAMS, pc_validate,
        caller=f"agent_gen:conv_content:{agent_id}",
        max_retries=max_retries,
    )


# ---------------------------------------------------------------------------
# 顶层 generate_skills 及其子步骤
# ---------------------------------------------------------------------------

async def generate_skills(
    llm: BaseLLMService,
    confirmed_agents: List[Dict[str, str]],
    topic: str,
    description: str,
    phase: str = "div",
    max_retries: int = 3,
    on_progress: Optional[Any] = None,
    eval_dimensions: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """为已确认角色生成完整 Skill 文件并写入 ``config/agents_{phase}/``。

    流程：备份 -> 清空 -> 分配 ID -> 并行生成 -> L2 重试 -> L3 校验 -> 收集。
    """
    if phase not in ("div", "conv"):
        raise ValueError(f"phase 必须是 'div' 或 'conv'，实际: {phase}")

    agents_dir = (
        app_config.AGENTS_DIV_DIR if phase == "div" else app_config.AGENTS_CONV_DIR
    )
    backup_dir = backup_agents_dir(agents_dir, app_config.AGENT_BACKUPS_DIR)
    clear_agents_dir(agents_dir)

    agent_ids = allocate_agent_ids(confirmed_agents, phase)

    results = await _run_generation_tasks(
        llm, agent_ids, confirmed_agents, topic, description,
        phase, max_retries, eval_dimensions,
    )

    results = await _retry_disk_failures(
        llm, agent_ids, confirmed_agents, results, topic, description,
        phase, max_retries, eval_dimensions,
    )

    if phase == "conv":
        results = apply_conv_dimension_validation(
            agent_ids, results, eval_dimensions or [],
        )

    return collect_results(agent_ids, results, backup_dir, phase)


async def _run_generation_tasks(
    llm: BaseLLMService,
    agent_ids: List[str],
    confirmed_agents: List[Dict[str, str]],
    topic: str,
    description: str,
    phase: str,
    max_retries: int,
    eval_dimensions: Optional[List[Dict[str, str]]],
) -> list:
    """并行执行所有 Agent 的生成任务。"""
    if phase == "conv":
        tasks = [
            generate_single_conv_agent(
                llm, aid, ag, topic, description,
                ag.get("eval_dimension_keys", []),
                eval_dimensions or [], max_retries,
            )
            for aid, ag in zip(agent_ids, confirmed_agents)
        ]
    else:
        tasks = [
            generate_single_agent(llm, aid, ag, topic, description, max_retries)
            for aid, ag in zip(agent_ids, confirmed_agents)
        ]
    return await asyncio.gather(*tasks, return_exceptions=True)


async def _retry_disk_failures(
    llm: BaseLLMService,
    agent_ids: List[str],
    confirmed_agents: List[Dict[str, str]],
    results: list,
    topic: str,
    description: str,
    phase: str,
    max_retries: int,
    eval_dimensions: Optional[List[Dict[str, str]]],
) -> list:
    """L2：对写盘校验失败的 Agent 重试一次完整的 LLM + 写盘流程。"""
    retry_indices = [
        i for i, r in enumerate(results)
        if not isinstance(r, Exception)
        and isinstance(r, dict)
        and not r.get("error")
        and not verify_agent_on_disk(agent_ids[i], phase)[0]
    ]
    if not retry_indices:
        return list(results)

    logger.warning(
        f"[AgentGen] L2 校验发现 {len(retry_indices)} 个 Agent 写盘不完整，将重试："
        f"{[agent_ids[i] for i in retry_indices]}"
    )

    retried = list(results)
    retry_tasks = build_retry_tasks(
        llm, agent_ids, confirmed_agents, retry_indices,
        topic, description, phase, max_retries, eval_dimensions,
    )
    retry_results = await asyncio.gather(*retry_tasks, return_exceptions=True)

    for idx, new_res in zip(retry_indices, retry_results):
        retried[idx] = new_res
        if (
            not isinstance(new_res, Exception)
            and isinstance(new_res, dict)
            and not new_res.get("error")
        ):
            ok, err = verify_agent_on_disk(agent_ids[idx], phase)
            if not ok:
                retried[idx] = {"error": f"写盘校验重试仍失败：{err}"}
                logger.error(
                    f"[AgentGen] L2 retry failed for {agent_ids[idx]}: {err}"
                )

    return retried
