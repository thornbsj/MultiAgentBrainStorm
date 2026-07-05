"""Agent 生成服务 — 共享工具函数与常量。

JSON 解析、LLM 重试逻辑、Agent ID 生成等被 agent_recommend / skill_generator
共同依赖的底层工具集中于此。
"""

import json
import logging
import os
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

from config import app_config
from loaders.config_loader import (
    save_agent_config,
    save_personal_content,
    save_skill_file,
    save_skills_manifest,
)
from models.agent import LLMParams
from services.llm_service import BaseLLMService

logger = logging.getLogger(__name__)


# 默认 LLM 参数（Agent 生成使用较低温度以保证 JSON 稳定性）
RECOMMEND_PARAMS = LLMParams(temperature=0.7, top_p=0.9)
SKILL_WRITER_PARAMS = LLMParams(temperature=0.8, top_p=0.95)


# ---------------------------------------------------------------------------
# JSON 解析工具
# ---------------------------------------------------------------------------

def strip_code_fences(text: str) -> str:
    """剥离 Markdown ```json ... ``` 代码块包裹。"""
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def safe_parse_json(text: str) -> Tuple[Optional[dict], Optional[str]]:
    """尝试解析 JSON，失败时返回 ``(None, error_msg)``。"""
    cleaned = strip_code_fences(text)
    try:
        return json.loads(cleaned), None
    except json.JSONDecodeError as e:
        try:
            return json.loads("{" + cleaned + "}"), None
        except json.JSONDecodeError:
            return None, f"JSON 解析失败：{e}\n原始输出前 200 字：{cleaned[:200]}"


# ---------------------------------------------------------------------------
# 通用重试工具
# ---------------------------------------------------------------------------

async def retry_json_call(
    llm: BaseLLMService,
    messages_fn: Callable[[str], List[dict]],
    params: LLMParams,
    validate: Callable[[dict], Tuple[bool, Optional[str]]],
    caller: str,
    max_retries: int = 3,
    schema_hint: str = "",
) -> dict:
    """通用 JSON LLM 调用重试循环。

    *messages_fn* 接收上一次错误（首次为空串）并返回消息列表；
    *validate* 对解析后的 dict 返回 ``(ok, error_msg)``。
    全部重试失败时抛出 ``RuntimeError``。
    """
    last_error = ""
    for attempt in range(1, max_retries + 1):
        messages = messages_fn(last_error)
        response_text = await llm.chat(messages, params, caller=caller)
        parsed, error = safe_parse_json(response_text)
        if error:
            last_error = error
            logger.warning(f"[{caller}] attempt={attempt} JSON parse failed: {error}")
            continue
        ok, val_error = validate(parsed)
        if not ok:
            last_error = val_error or "validation failed"
            if schema_hint:
                last_error += f"\n{schema_hint}"
            logger.warning(f"[{caller}] attempt={attempt} schema invalid: {last_error}")
            continue
        return parsed

    raise RuntimeError(
        f"{caller} 失败：{max_retries} 次尝试均未能输出合法 JSON。最后错误：{last_error}"
    )


async def retry_text_call(
    llm: BaseLLMService,
    messages_fn: Callable[[str], List[dict]],
    params: LLMParams,
    validate: Callable[[str], Tuple[bool, Optional[str]]],
    caller: str,
    max_retries: int = 3,
) -> str:
    """通用纯文本 LLM 调用重试循环。

    *messages_fn* / *validate* 同 :func:`retry_json_call`，但 validate 接收纯文本。
    全部重试失败时抛出 ``RuntimeError``。
    """
    last_error = ""
    for attempt in range(1, max_retries + 1):
        messages = messages_fn(last_error)
        response_text = await llm.chat(messages, params, caller=caller)
        response_text = response_text.strip()
        ok, error = validate(response_text)
        if not ok:
            last_error = error or "validation failed"
            logger.warning(f"[{caller}] attempt={attempt} failed: {last_error}")
            continue
        return response_text

    raise RuntimeError(
        f"{caller} 失败：{max_retries} 次尝试均失败。最后错误：{last_error}"
    )


# ---------------------------------------------------------------------------
# Agent ID 生成
# ---------------------------------------------------------------------------

def make_agent_id(name: str, existing_ids: set, phase_prefix: str = "") -> str:
    """根据角色名称生成稳定的英文 id，保证在 *existing_ids* 中唯一。

    优先使用拼音 / 英文 slugify；中文且无 pypinyin 时使用短哈希后缀；
    冲突时追加数字后缀。
    """
    base = ""
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in name)

    if has_cjk:
        try:
            from pypinyin import lazy_pinyin
            base = "_".join(lazy_pinyin(name))
        except ImportError:
            pass

    if not base:
        nfkd = unicodedata.normalize("NFKD", name)
        base = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
        base = re.sub(r"[^a-zA-Z0-9]+", "_", base).strip("_").lower()

    if not base:
        import hashlib
        digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:6]
        base = digest

    if phase_prefix:
        base = f"{phase_prefix}_{base}"

    candidate = base
    suffix = 2
    while candidate in existing_ids:
        candidate = f"{base}_{suffix}"
        suffix += 1
    return candidate


# ---------------------------------------------------------------------------
# Manifest 构建
# ---------------------------------------------------------------------------

def build_manifest(
    phase_label: str,
    manifest_intro: str,
    skills: List[Dict[str, str]],
) -> str:
    """根据技能列表生成 ``skills_manifest.md`` 内容（Markdown 表格）。"""
    lines: List[str] = []
    if manifest_intro:
        lines.append(manifest_intro.strip())
        lines.append("")
    lines.append(f"## {phase_label}技能清单\n")
    lines.append("| 触发场景 | 应读取的技能文件 | 激活目的 |")
    lines.append("|----------|------------------|----------|")
    for s in skills:
        trigger = (s.get("trigger") or "默认触发").replace("|", "\\|")
        filename = s.get("filename", "")
        purpose = (s.get("purpose") or "").replace("|", "\\|")
        lines.append(f"| {trigger} | `{filename}` | {purpose} |")
    lines.append("")
    lines.append(
        "使用说明：当讨论主题符合触发场景时，LLM 应优先使用 `read_skill` 函数读取对应技能文件。"
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 写盘
# ---------------------------------------------------------------------------

def write_div_agent_to_disk(
    agent_id: str,
    agent_info: Dict[str, str],
    parsed: dict,
    phase_label: str,
) -> int:
    """将发散轮 Agent 写入磁盘，返回 skills 数量。"""
    agents_dir = app_config.AGENTS_DIV_DIR
    agent_dir = os.path.join(agents_dir, agent_id)

    meta_dict = {
        "id": agent_id,
        "name": agent_info["name"],
        "personality": parsed["personality"].strip(),
        "avatar_url": "",
        "llm_params": {
            "temperature": 1.0,
            "top_p": 1.0,
            "presence_penalty": 0.2,
            "frequency_penalty": 0.0,
        },
        "JumpThinking": False,
    }
    save_agent_config(agent_dir, meta_dict)

    skills_list = []
    for s in parsed["skills"]:
        filename = s["filename"].strip()
        if not filename.endswith(".md"):
            filename += ".md"
        save_skill_file(agent_dir, filename, s["content"])
        skills_list.append({
            "filename": filename,
            "trigger": s.get("trigger", ""),
            "purpose": s.get("purpose", ""),
        })

    manifest_content = build_manifest(
        phase_label=phase_label,
        manifest_intro=parsed.get("manifest_intro", ""),
        skills=skills_list,
    )
    save_skills_manifest(agent_dir, manifest_content)
    return len(skills_list)


def write_conv_agent_to_disk(
    agent_id: str,
    agent_info: Dict[str, str],
    personality: str,
    dim_keys: List[str],
    personal_content: str,
) -> List[str]:
    """将标准轮 Agent 写入磁盘，返回 dim_keys。"""
    agents_dir = app_config.AGENTS_CONV_DIR
    agent_dir = os.path.join(agents_dir, agent_id)

    meta_dict = {
        "id": agent_id,
        "name": agent_info["name"],
        "personality": personality,
        "avatar_url": "",
        "llm_params": {
            "temperature": 1.0,
            "top_p": 1.0,
            "presence_penalty": 0.0,
            "frequency_penalty": 0.0,
        },
        "eval_dimension_keys": dim_keys,
    }
    save_agent_config(agent_dir, meta_dict)
    save_personal_content(agent_dir, personal_content)
    return dim_keys


# ---------------------------------------------------------------------------
# generate_skills 编排辅助
# ---------------------------------------------------------------------------

def allocate_agent_ids(
    confirmed_agents: List[Dict[str, str]], phase: str,
) -> List[str]:
    """为确认的角色列表分配唯一 ID。"""
    existing_ids: set = set()
    agent_ids: List[str] = []
    phase_prefix = "div" if phase == "div" else "conv"
    for ag in confirmed_agents:
        aid = make_agent_id(ag.get("name", ""), existing_ids, phase_prefix)
        agent_ids.append(aid)
        existing_ids.add(aid)
    return agent_ids


def collect_results(
    agent_ids: List[str],
    results: list,
    backup_dir: str,
    phase: str,
) -> Dict[str, Any]:
    """收集并行生成结果，返回汇总字典。"""
    success_ids: List[str] = []
    errors: Dict[str, str] = {}
    for aid, res in zip(agent_ids, results):
        if isinstance(res, Exception):
            errors[aid] = f"{type(res).__name__}: {res}"
            logger.error(f"[AgentGen] generate {aid} FAILED: {res}")
        elif isinstance(res, dict) and res.get("error"):
            errors[aid] = res["error"]
        else:
            success_ids.append(aid)
    return {
        "agent_ids": success_ids,
        "errors": errors,
        "backup_dir": backup_dir or "",
        "phase": phase,
    }


def build_retry_tasks(
    llm: BaseLLMService,
    agent_ids: List[str],
    confirmed_agents: List[Dict[str, str]],
    retry_indices: List[int],
    topic: str,
    description: str,
    phase: str,
    max_retries: int,
    eval_dimensions: Optional[List[Dict[str, str]]],
) -> list:
    """构建 L2 重试任务列表。

    为避免循环导入，内部延迟导入 ``skill_generator`` 中的生成函数。
    """
    from services.skill_generator import (
        generate_single_agent,
        generate_single_conv_agent,
    )

    tasks = []
    for i in retry_indices:
        aid = agent_ids[i]
        ag = confirmed_agents[i]
        if phase == "conv":
            tasks.append(generate_single_conv_agent(
                llm, aid, ag, topic, description,
                ag.get("eval_dimension_keys", []),
                eval_dimensions or [], max_retries,
            ))
        else:
            tasks.append(generate_single_agent(
                llm, aid, ag, topic, description, max_retries,
            ))
    return tasks


def apply_conv_dimension_validation(
    agent_ids: List[str],
    results: list,
    eval_dimensions: List[Dict[str, str]],
) -> list:
    """L3：对标准轮结果应用维度 key 校验。"""
    from services.skill_verification import verify_conv_dimension_keys

    success_aids = [
        aid for aid, r in zip(agent_ids, results)
        if not isinstance(r, Exception)
        and isinstance(r, dict)
        and not r.get("error")
    ]
    l3_errors = verify_conv_dimension_keys(success_aids, eval_dimensions)
    if not l3_errors:
        return results

    logger.error(f"[AgentGen] L3 dimension validation failed: {l3_errors}")
    patched: list = []
    for aid, r in zip(agent_ids, results):
        if aid in l3_errors:
            patched.append({"error": l3_errors[aid]})
        else:
            patched.append(r)
    return patched
