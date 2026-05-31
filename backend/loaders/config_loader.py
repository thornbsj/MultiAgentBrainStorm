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
        except Exception as e:
            logger.warning(f"Failed to load agent from {agent_dir}: {e}")
    return agents


def load_skills_manifest(agent_dir: str) -> str:
    """加载 Agent 的技能清单文件（skills_manifest.md）"""
    manifest_path = os.path.join(agent_dir, "skills_manifest.md")
    if not os.path.isfile(manifest_path):
        return ""
    with open(manifest_path, "r", encoding="utf-8") as f:
        return f.read().strip()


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
        except Exception:
            continue
    return None
