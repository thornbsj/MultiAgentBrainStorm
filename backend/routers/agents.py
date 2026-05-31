"""Agent路由 — Agent配置查询与动态更新"""
import json
import os
from typing import List, Optional

from fastapi import APIRouter, HTTPException

from config import app_config
from loaders.config_loader import (
    get_agent_dir,
    load_agent_meta,
    load_all_agents,
    load_skills_manifest,
)
from models.agent import AgentState

router = APIRouter(prefix="/api/agents", tags=["agents"])


def _find_agent_dir(agent_id: str) -> Optional[str]:
    """在发散轮和标准轮两个目录中查找 Agent"""
    for agents_dir in [app_config.AGENTS_DIV_DIR, app_config.AGENTS_CONV_DIR]:
        result = get_agent_dir(agents_dir, agent_id)
        if result:
            return result
    return None


def _load_agents_from_dir(agents_dir: str) -> List[dict]:
    """从指定目录加载所有 Agent 配置"""
    metas = load_all_agents(agents_dir)
    result = []
    for meta in metas:
        agent_dir = get_agent_dir(agents_dir, meta.id)
        manifest = load_skills_manifest(agent_dir) if agent_dir else ""
        state = AgentState.from_meta(meta, skills_manifest=manifest)
        result.append(state.model_dump())
    return result


@router.get("")
async def get_agents():
    """获取所有Agent配置（按发散轮/标准轮分组）"""
    return {
        "divergence": _load_agents_from_dir(app_config.AGENTS_DIV_DIR),
        "convergence": _load_agents_from_dir(app_config.AGENTS_CONV_DIR),
    }


@router.get("/{agent_id}", response_model=dict)
async def get_agent(agent_id: str):
    """获取单个Agent配置"""
    agent_dir = _find_agent_dir(agent_id)
    if not agent_dir:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found")
    meta = load_agent_meta(agent_dir)
    manifest = load_skills_manifest(agent_dir)
    state = AgentState.from_meta(meta, skills_manifest=manifest)
    return state.model_dump()


@router.put("/{agent_id}")
async def update_agent(agent_id: str, update_data: dict):
    """动态更新 Agent 配置（运行时生效，无需重启）"""
    agent_dir = _find_agent_dir(agent_id)
    if not agent_dir:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found")

    # 读取现有 agent.json
    meta_path = os.path.join(agent_dir, "agent.json")
    with open(meta_path, "r", encoding="utf-8") as f:
        config_data = json.load(f)

    # 允许更新的字段
    allowed_fields = {"personality"}
    allowed_llm_fields = {"temperature", "top_p", "presence_penalty", "frequency_penalty"}

    for key, value in update_data.items():
        if key in allowed_fields:
            config_data[key] = value
        elif key == "llm_params" and isinstance(value, dict):
            if "llm_params" not in config_data:
                config_data["llm_params"] = {}
            for lk, lv in value.items():
                if lk in allowed_llm_fields:
                    config_data["llm_params"][lk] = lv

    # 写回 agent.json（持久化）
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(config_data, f, ensure_ascii=False, indent=2)

    # 返回更新后的完整配置
    meta = load_agent_meta(agent_dir)
    manifest = load_skills_manifest(agent_dir)
    state = AgentState.from_meta(meta, skills_manifest=manifest)
    return state.model_dump()


@router.get("/{agent_id}/skills", response_model=dict)
async def get_agent_skills(agent_id: str):
    """获取Agent的技能清单和可用技能文件列表"""
    agent_dir = _find_agent_dir(agent_id)
    if not agent_dir:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found")
    from loaders.config_loader import list_skill_files
    manifest = load_skills_manifest(agent_dir)
    files = list_skill_files(agent_dir)
    return {
        "agent_id": agent_id,
        "skills_manifest": manifest,
        "skill_files": files,
    }
