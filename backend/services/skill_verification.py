"""Skill 写盘后校验 — L2 完整性校验与 L3 维度 key 合法性校验。"""

import json
import logging
import os
import re
from typing import Dict, List, Optional, Tuple

from config import app_config

logger = logging.getLogger(__name__)


def verify_agent_on_disk(agent_id: str, phase: str) -> Tuple[bool, str]:
    """L2：校验单个 Agent 写盘完整性。

    检查 agent.json / skills_manifest.md / skill 文件 / personal_content.md
    是否存在且内容合法。
    """
    agents_dir = (
        app_config.AGENTS_DIV_DIR if phase == "div" else app_config.AGENTS_CONV_DIR
    )
    agent_dir = os.path.join(agents_dir, agent_id)
    agent_json_path = os.path.join(agent_dir, "agent.json")

    if not os.path.isfile(agent_json_path):
        return False, "agent.json 未落盘"
    try:
        with open(agent_json_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
        return False, f"agent.json 解析失败：{e}"

    if not meta.get("id") or not meta.get("name"):
        return False, "agent.json 缺少 id/name"
    if not (meta.get("personality") or "").strip():
        return False, "agent.json 缺少 personality"

    if phase == "div":
        ok, err = _verify_div_skills(agent_dir)
        if not ok:
            return False, err

    if phase == "conv":
        pc_path = os.path.join(agent_dir, "personal_content.md")
        if not os.path.isfile(pc_path) or os.path.getsize(pc_path) == 0:
            return False, "personal_content.md 缺失或为空"

    return True, ""


def _verify_div_skills(agent_dir: str) -> Tuple[bool, str]:
    """校验发散轮 skills_manifest.md 及关联 skill 文件。"""
    manifest_path = os.path.join(agent_dir, "skills_manifest.md")
    if not os.path.isfile(manifest_path) or os.path.getsize(manifest_path) == 0:
        return False, "skills_manifest.md 缺失或为空"

    declared_files: List[str] = []
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            for line in f:
                m = re.search(r"`([^`]+\.md)`", line)
                if m:
                    declared_files.append(m.group(1))
    except (OSError, UnicodeDecodeError) as e:
        return False, f"skills_manifest.md 读取失败：{e}"

    if not declared_files:
        return False, "skills_manifest.md 未声明任何 skill 文件"

    skills_dir = os.path.join(agent_dir, "skills")
    for fname in declared_files:
        fpath = os.path.join(skills_dir, fname)
        if not os.path.isfile(fpath) or os.path.getsize(fpath) == 0:
            return False, f"skill 文件缺失或为空：{fname}"
    return True, ""


def verify_conv_dimension_keys(
    agent_ids: List[str],
    eval_dimensions: List[Dict[str, str]],
) -> Dict[str, str]:
    """L3：校验标准轮 Agent 的 ``eval_dimension_keys`` 业务合法性。

    返回 ``{agent_id: error_msg}``；空 dict 表示全部合法。
    """
    errors: Dict[str, str] = {}
    valid_keys = {
        d.get("key")
        for d in (eval_dimensions or [])
        if isinstance(d, dict) and d.get("key")
    }
    covered: set = set()
    agents_dir = app_config.AGENTS_CONV_DIR

    for aid in agent_ids:
        aid_error = _check_single_agent_dims(aid, agents_dir, valid_keys, covered)
        if aid_error:
            errors[aid] = aid_error

    if valid_keys:
        missing = valid_keys - covered
        if missing:
            report_to = agent_ids[0] if agent_ids else "global"
            errors.setdefault(report_to, "")
            errors[report_to] = (
                errors[report_to]
                + f"；维度覆盖不全，以下 key 无 Agent 负责：{sorted(missing)}"
            ).lstrip("；")

    return errors


def _check_single_agent_dims(
    aid: str,
    agents_dir: str,
    valid_keys: set,
    covered: set,
) -> Optional[str]:
    """检查单个 Agent 的 eval_dimension_keys，合法时更新 *covered*。"""
    agent_json_path = os.path.join(agents_dir, aid, "agent.json")
    try:
        with open(agent_json_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
        return f"无法读取 agent.json 以校验维度：{e}"

    keys = meta.get("eval_dimension_keys")
    if not isinstance(keys, list) or len(keys) == 0:
        return "eval_dimension_keys 为空（未分配到任何评分维度）"

    non_str = [k for k in keys if not isinstance(k, str)]
    if non_str:
        return f"eval_dimension_keys 含非字符串元素：{non_str}"

    empty_or_ws = [k for k in keys if not k.strip()]
    if empty_or_ws:
        return "eval_dimension_keys 含空串或仅空白"

    if len(keys) != len(set(keys)):
        return "eval_dimension_keys 含重复 key"

    unknown = [k for k in keys if k not in valid_keys]
    if unknown:
        return f"eval_dimension_keys 含未知 key：{unknown}"

    covered.update(keys)
    return None
