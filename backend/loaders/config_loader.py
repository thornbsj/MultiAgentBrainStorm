import json
import logging
import os
from typing import Dict, List, Optional

from models.agent import AgentMeta

logger = logging.getLogger(__name__)


def scan_agent_dirs(agents_dir: str) -> List[str]:
    """扫描 agents 目录，返回包含 agent.json 的子目录路径列表"""
    dirs = []
    if not os.path.isdir(agents_dir):
        return dirs
    for name in sorted(os.listdir(agents_dir)):
        agent_dir = os.path.join(agents_dir, name)
        if os.path.isdir(agent_dir) and os.path.isfile(os.path.join(agent_dir, "agent.json")):
            dirs.append(agent_dir)
    return dirs


def load_agent_meta(agent_dir: str) -> AgentMeta:
    """从 agent_dir/agent.json 加载 Agent 元数据"""
    meta_path = os.path.join(agent_dir, "agent.json")
    with open(meta_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return AgentMeta(**data)


def load_all_agents(agents_dir: str) -> List[AgentMeta]:
    """扫描并加载所有 Agent 元数据"""
    agents = []
    for agent_dir in scan_agent_dirs(agents_dir):
        try:
            agents.append(load_agent_meta(agent_dir))
        except (json.JSONDecodeError, OSError, KeyError, TypeError, ValueError) as e:
            logger.warning(f"Failed to load agent from {agent_dir}: {e}")
    return agents


def load_baseline_agent(baseline_dir: str) -> Optional[AgentMeta]:
    """Load single baseline agent from directory root (no subdirectories).
    
    Baseline mode uses a simplified directory structure where agent.json
    is placed directly at the root of the baseline directory.
    
    Args:
        baseline_dir: Path to baseline directory containing agent.json at root
        
    Returns:
        AgentMeta instance or None if not found
    """
    agent_json_path = os.path.join(baseline_dir, "agent.json")
    if not os.path.exists(agent_json_path):
        logger.warning(f"Baseline agent.json not found at {agent_json_path}")
        return None
    
    try:
        with open(agent_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return AgentMeta(**data)
    except (json.JSONDecodeError, OSError, KeyError, TypeError, ValueError) as e:
        logger.error(f"Failed to load baseline agent from {agent_json_path}: {e}")
        return None


def load_skills_manifest(agent_dir: str) -> str:
    """加载 Agent 的技能清单文件（skills_manifest.md）"""
    manifest_path = os.path.join(agent_dir, "skills_manifest.md")
    if not os.path.isfile(manifest_path):
        return ""
    with open(manifest_path, "r", encoding="utf-8") as f:
        return f.read().strip()




def load_personal_content(agent_dir: str) -> str:
    """加载标准轮 Agent 的角色内容文件（personal_content.md），缺失时返回空字符串。
    发散轮 Agent 不包含此文件，属正常情况。"""
    content_path = os.path.join(agent_dir, "personal_content.md")
    if not os.path.isfile(content_path):
        return ""
    with open(content_path, "r", encoding="utf-8") as f:
        return f.read().strip()


def save_personal_content(agent_dir: str, content: str) -> str:
    """写入 personal_content.md 到指定目录，返回文件路径"""
    os.makedirs(agent_dir, exist_ok=True)
    content_path = os.path.join(agent_dir, "personal_content.md")
    with open(content_path, "w", encoding="utf-8") as f:
        f.write(content)
    return content_path

def list_skill_files(agent_dir: str) -> List[str]:
    """列出 Agent skills/ 目录下的所有 .md 文件名"""
    skills_dir = os.path.join(agent_dir, "skills")
    if not os.path.isdir(skills_dir):
        return []
    return sorted(f for f in os.listdir(skills_dir) if f.endswith(".md"))


def load_skill_file(agent_dir: str, filename: str) -> str:
    """加载单个 skill 文件内容"""
    filepath = os.path.join(agent_dir, "skills", filename)
    if not os.path.isfile(filepath):
        return ""
    with open(filepath, "r", encoding="utf-8") as f:
        return f.read().strip()


def load_all_skill_files(agent_dir: str) -> str:
    """加载 Agent skills/ 目录下所有 .md 文件，拼接为字符串"""
    filenames = list_skill_files(agent_dir)
    texts = []
    for filename in filenames:
        content = load_skill_file(agent_dir, filename)
        if content:
            texts.append(content)
    return "\n\n".join(texts)


def load_selected_skills(agent_dir: str, selected_filenames: List[str]) -> str:
    """加载指定的 skill 文件，拼接为字符串"""
    texts = []
    for filename in selected_filenames:
        content = load_skill_file(agent_dir, filename)
        if content:
            texts.append(content)
    return "\n\n".join(texts)


def get_agent_dir(agents_dir: str, agent_id: str) -> Optional[str]:
    """根据 agent_id 查找对应的 agent 目录路径"""
    candidate = os.path.join(agents_dir, agent_id)
    if os.path.isdir(candidate) and os.path.isfile(os.path.join(candidate, "agent.json")):
        return candidate
    # 回退：遍历目录查找 id 匹配的 agent
    for agent_dir in scan_agent_dirs(agents_dir):
        try:
            meta = load_agent_meta(agent_dir)
            if meta.id == agent_id:
                return agent_dir
        except (json.JSONDecodeError, OSError, KeyError, TypeError, ValueError) as e:
            logger.debug(f"加载 Agent 元数据失败 {agent_dir}: {e}")
            continue
    return None


# ─────────────────────────────────────────────────────────────────────────────
# 写操作（用于智能 Agent 生成）
# ─────────────────────────────────────────────────────────────────────────────

import shutil
from datetime import datetime


def save_agent_config(agent_dir: str, meta_dict: dict) -> str:
    """写入 agent.json 到指定目录，返回文件路径"""
    os.makedirs(agent_dir, exist_ok=True)
    meta_path = os.path.join(agent_dir, "agent.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_dict, f, ensure_ascii=False, indent=2)
    return meta_path


def save_skill_file(agent_dir: str, filename: str, content: str) -> str:
    """写入单个 skill 文件到 agent_dir/skills/，返回文件路径"""
    skills_dir = os.path.join(agent_dir, "skills")
    os.makedirs(skills_dir, exist_ok=True)
    filepath = os.path.join(skills_dir, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    return filepath


def save_skills_manifest(agent_dir: str, content: str) -> str:
    """写入 skills_manifest.md 到指定目录，返回文件路径"""
    os.makedirs(agent_dir, exist_ok=True)
    manifest_path = os.path.join(agent_dir, "skills_manifest.md")
    with open(manifest_path, "w", encoding="utf-8") as f:
        f.write(content)
    return manifest_path


def backup_agents_dir(agents_dir: str, backup_root: str) -> Optional[str]:
    """将 agents_dir 备份到 backup_root/{timestamp}/<dirname>/，返回备份目录路径。
    如果源目录不存在或为空则跳过。
    """
    if not os.path.isdir(agents_dir):
        return None
    entries = [e for e in os.listdir(agents_dir) if os.path.isdir(os.path.join(agents_dir, e))]
    if not entries:
        return None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_base = os.path.join(backup_root, timestamp)
    os.makedirs(backup_base, exist_ok=True)

    dir_name = os.path.basename(agents_dir)
    backup_dir = os.path.join(backup_base, dir_name)
    shutil.copytree(agents_dir, backup_dir)
    logger.info(f"Backed up {agents_dir} -> {backup_dir}")
    return backup_dir


def clear_agents_dir(agents_dir: str) -> None:
    """清空 agents_dir 下的所有子目录（保留 agents_dir 本身）"""
    if not os.path.isdir(agents_dir):
        return
    for name in os.listdir(agents_dir):
        path = os.path.join(agents_dir, name)
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass
