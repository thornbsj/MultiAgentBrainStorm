"""Agent路由 — Agent配置查询与动态更新"""
import json
import logging
import os
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from config import app_config
from loaders.config_loader import (
    get_agent_dir,
    load_agent_meta,
    load_all_agents,
    load_personal_content,
    load_skills_manifest,
)
from models.agent import AgentState
from models.session import EvalDimension

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/agents", tags=["agents"])


# ─────────────────────────────────────────────────────────────────────────────
# 请求体模型
# ─────────────────────────────────────────────────────────────────────────────

class _Candidate(BaseModel):
    name: str
    summary: str
    eval_dimension_keys: Optional[List[str]] = None


class _GenerateCandidatesReq(BaseModel):
    topic: str
    description: str = ""
    phase: str = "div"  # "div" | "conv"
    count_min: int = Field(default=4, ge=1, le=10)
    count_max: int = Field(default=6, ge=1, le=10)
    eval_dimensions: Optional[List[EvalDimension]] = None


class _GenerateSkillsReq(BaseModel):
    agents: List[_Candidate]
    topic: str
    description: str = ""
    phase: str = "div"  # "div" | "conv"
    eval_dimensions: list = []  # 标准轮评分维度（phase=conv 时使用）


# ─────────────────────────────────────────────────────────────────────────────
# Agent 生成服务单例（懒加载）
# ─────────────────────────────────────────────────────────────────────────────

_generator_service = None


def _get_generator_service():
    """懒加载 AgentGeneratorService，每次请求复用同一个实例"""
    global _generator_service
    if _generator_service is None:
        from services.llm_service import DashScopeLLMService
        from services.agent_generator_service import AgentGeneratorService
        from ws.hub import manager as ws_hub

        llm = DashScopeLLMService(
            api_key=app_config.DASHSCOPE_API_KEY,
            model=app_config.DASHSCOPE_MODEL,
            timeout=app_config.LLM_TIMEOUT,
            log_path=app_config.LLM_LOG_PATH,
            ws_hub=ws_hub,
        )
        _generator_service = AgentGeneratorService(llm_service=llm, ws_hub=ws_hub)
    return _generator_service


async def _broadcast_agents_reloaded(phase: str, agent_ids: List[str]) -> None:
    """通知前端 Agent 列表已更新"""
    try:
        from ws.hub import manager as ws_hub
        await ws_hub.broadcast({
            "type": "agents_reloaded",
            "data": {"phase": phase, "agent_ids": agent_ids},
        })
    except (ConnectionError, RuntimeError, OSError) as e:
        logger.warning(f"broadcast agents_reloaded failed: {e}")


def _infer_phase_from_dir(agent_dir: str) -> str:
    """根据 Agent 目录路径推断 phase（'div' 或 'conv'）。"""
    norm = os.path.normpath(agent_dir)
    if norm.startswith(os.path.normpath(app_config.AGENTS_CONV_DIR)):
        return "conv"
    return "div"


def _find_agent_dir(agent_id: str, phase: str = None) -> Optional[str]:
    """在发散轮和标准轮两个目录中查找 Agent。
    若指定 phase ('div'|'conv')，优先搜索对应目录，避免同名 Agent 命中错误目录。
    """
    if phase == 'div':
        dirs = [app_config.AGENTS_DIV_DIR, app_config.AGENTS_CONV_DIR]
    elif phase == 'conv':
        dirs = [app_config.AGENTS_CONV_DIR, app_config.AGENTS_DIV_DIR]
    else:
        dirs = [app_config.AGENTS_DIV_DIR, app_config.AGENTS_CONV_DIR]
    for agents_dir in dirs:
        result = get_agent_dir(agents_dir, agent_id)
        if result:
            return result
    return None


def _load_agents_from_dir(agents_dir: str) -> List[dict]:
    """从指定目录加载所有 Agent 配置，按 phase 加载对应文件。"""
    phase = "conv" if os.path.normpath(agents_dir) == os.path.normpath(app_config.AGENTS_CONV_DIR) else "div"
    metas = load_all_agents(agents_dir)
    result = []
    for meta in metas:
        agent_dir = get_agent_dir(agents_dir, meta.id)
        if phase == "div":
            manifest = load_skills_manifest(agent_dir) if agent_dir else ""
            state = AgentState.from_meta(meta, skills_manifest=manifest)
        else:
            personal_content = load_personal_content(agent_dir) if agent_dir else ""
            state = AgentState.from_meta(meta, personal_content=personal_content)
        result.append(state.model_dump())
    return result


@router.post("/generate-candidates")
async def generate_candidates(req: _GenerateCandidatesReq):
    """根据主题 + 描述推荐角色候选列表（发散轮或标准轮各一组）"""
    if req.phase not in ("div", "conv"):
        raise HTTPException(status_code=400, detail=f"phase 必须是 'div' 或 'conv'，实际: {req.phase}")
    if not req.topic.strip():
        raise HTTPException(status_code=400, detail="topic 不能为空")

    service = _get_generator_service()
    try:
        eval_dims_dicts = [d.model_dump() for d in req.eval_dimensions] if req.eval_dimensions else None
        candidates = await service.recommend(
            topic=req.topic,
            description=req.description,
            phase=req.phase,
            count_min=req.count_min,
            count_max=req.count_max,
            eval_dimensions=eval_dims_dicts,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except (ConnectionError, TimeoutError, OSError, ValueError, KeyError, TypeError) as e:
        logger.exception("generate_candidates failed")
        raise HTTPException(status_code=500, detail=f"角色推荐失败: {e}")

    return {"phase": req.phase, "candidates": candidates}


@router.post("/generate-skills")
async def generate_skills(req: _GenerateSkillsReq):
    """为确认的角色列表生成完整 Skill 文件并写入 config/agents_{phase}/。

    会先备份旧目录，再清空并写入新 Agent 文件。
    """
    if req.phase not in ("div", "conv"):
        raise HTTPException(status_code=400, detail=f"phase 必须是 'div' 或 'conv'，实际: {req.phase}")
    if not req.agents:
        raise HTTPException(status_code=400, detail="agents 列表不能为空")
    if not req.topic.strip():
        raise HTTPException(status_code=400, detail="topic 不能为空")

    service = _get_generator_service()
    try:
        # 解析 eval_dimensions：优先使用请求体；为空时回退到磁盘持久化配置，
        # 避免前端缓存/状态陈旧导致生成的 Agent 使用旧评分标准
        if req.eval_dimensions:
            eval_dims = [
                d if isinstance(d, dict) else d.model_dump()
                for d in req.eval_dimensions
            ]
        else:
            from services.dimension_service import load_default_dimensions
            eval_dims = [d.model_dump() for d in load_default_dimensions()]

        result = await service.generate_skills(
            confirmed_agents=[a.model_dump() for a in req.agents],
            topic=req.topic,
            description=req.description,
            phase=req.phase,
            eval_dimensions=eval_dims,
        )
    except (ConnectionError, TimeoutError, OSError, ValueError, KeyError, TypeError, RuntimeError) as e:
        logger.exception("generate_skills failed")
        raise HTTPException(status_code=500, detail=f"Skill 生成失败: {e}")

    # 广播 reload 事件，让前端自动刷新 Agent 列表
    await _broadcast_agents_reloaded(req.phase, result.get("agent_ids", []))

    return {
        "success": len(result.get("errors", {})) == 0,
        "phase": req.phase,
        "agent_ids": result.get("agent_ids", []),
        "errors": result.get("errors", {}),
        "backup_dir": result.get("backup_dir", ""),
    }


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
    phase = _infer_phase_from_dir(agent_dir)
    if phase == "div":
        manifest = load_skills_manifest(agent_dir)
        state = AgentState.from_meta(meta, skills_manifest=manifest)
    else:
        personal_content = load_personal_content(agent_dir)
        state = AgentState.from_meta(meta, personal_content=personal_content)
    return state.model_dump()


@router.put("/{agent_id}")
async def update_agent(agent_id: str, update_data: dict):
    """动态更新 Agent 配置（运行时生效，无需重启）"""
    phase = update_data.pop("phase", None)  # 提取 phase 参数，用于定位正确目录
    agent_dir = _find_agent_dir(agent_id, phase=phase)
    if not agent_dir:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found")

    # 读取现有 agent.json
    meta_path = os.path.join(agent_dir, "agent.json")
    with open(meta_path, "r", encoding="utf-8") as f:
        config_data = json.load(f)

    # 允许更新的字段
    allowed_fields = {"personality", "eval_dimension_keys"}
    allowed_llm_fields = {"temperature", "top_p", "presence_penalty", "frequency_penalty"}

    for key, value in update_data.items():
        if key in allowed_fields:
            # eval_dimension_keys 必须是字符串列表
            if key == "eval_dimension_keys" and not isinstance(value, list):
                logger.warning(f"update_agent {agent_id}: eval_dimension_keys not a list, got {type(value)}")
                continue
            config_data[key] = value
            logger.info(f"update_agent {agent_id}: {key} = {value}")
        elif key == "llm_params" and isinstance(value, dict):
            if "llm_params" not in config_data:
                config_data["llm_params"] = {}
            for lk, lv in value.items():
                if lk in allowed_llm_fields:
                    config_data["llm_params"][lk] = lv

    # 写回 agent.json（原子写入：先写临时文件再重命名）
    tmp_path = meta_path + ".tmp"
    logger.info(f"update_agent {agent_id}: writing to {meta_path}")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(config_data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, meta_path)
        # 验证写入成功
        with open(meta_path, "r", encoding="utf-8") as f:
            verify = json.load(f)
        logger.info(
            f"update_agent {agent_id}: write verified, "
            f"eval_dimension_keys={verify.get('eval_dimension_keys', 'MISSING')}"
        )
    except (OSError, IOError, PermissionError) as e:
        logger.error(f"update_agent {agent_id}: file write FAILED for {meta_path}: {e}", exc_info=True)
        # 清理临时文件
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise HTTPException(status_code=500, detail=f"配置文件写入失败: {e}")

    # 返回更新后的完整配置
    meta = load_agent_meta(agent_dir)
    phase = _infer_phase_from_dir(agent_dir)
    if phase == "div":
        manifest = load_skills_manifest(agent_dir)
        state = AgentState.from_meta(meta, skills_manifest=manifest)
    else:
        personal_content = load_personal_content(agent_dir)
        state = AgentState.from_meta(meta, personal_content=personal_content)
    return state.model_dump()


@router.get("/{agent_id}/skills", response_model=dict)
async def get_agent_skills(agent_id: str):
    """获取 Agent 的技能清单和可用技能文件列表（仅发散轮 Agent 拥有技能）"""
    agent_dir = _find_agent_dir(agent_id)
    if not agent_dir:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found")
    phase = _infer_phase_from_dir(agent_dir)
    if phase == "conv":
        raise HTTPException(status_code=404, detail=f"标准轮 Agent '{agent_id}' 不含技能文件")
    from loaders.config_loader import list_skill_files
    manifest = load_skills_manifest(agent_dir)
    files = list_skill_files(agent_dir)
    return {
        "agent_id": agent_id,
        "skills_manifest": manifest,
        "skill_files": files,
    }
