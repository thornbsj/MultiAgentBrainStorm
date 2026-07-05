"""Session control route handlers (pause, resume, stop, confirm, step)."""
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .state import (
    _session_state,
    _pause_event,
    confirm_events,
    confirmed_topics_store,
    step_events,
    latest_graph_state,
    session_states,
    _PHASE_ORDER,
    get_confirm_event,
    get_step_event,
    cleanup_session_global_state,
    set_forced_phase,
)

logger = logging.getLogger(__name__)

control_router = APIRouter()


# ── Request models ──────────────────────────────────────────────────────────


class ConfirmTopicsRequest(BaseModel):
    session_id: str
    topics: list  # 用户编辑后的论点列表，每项至少包含 id 和 label
    conv_guidance: str = ""  # 标准轮指导语（可选）
    eval_dimensions: list = []  # 评分维度配置（可选）


class StepRequest(BaseModel):
    session_id: str
    auto_mode: bool | None = None
    # debug 模式下运行时可动态更新的观点数量配置
    diverge_max_original: int | None = None
    diverge_max_derivative: int | None = None
    deep_cultivate_max_derivative: int | None = None
    deep_cultivate_max_original: int | None = None


class ControlRequest(BaseModel):
    action: str
    target_phase: Optional[str] = None


# ── Routes ──────────────────────────────────────────────────────────────────


@control_router.post("/control")
async def control_session(req: ControlRequest):
    """
    统一会话控制端点
    action: "pause" | "resume" | "force_next_phase" | "force_stop"
    target_phase: 强制跳转到的目标阶段（仅 force_next_phase 时使用）
    """
    from ws.hub import manager as ws_hub

    action = req.action
    target_phase = req.target_phase
    status = _session_state["status"]

    if action == "pause":
        if status != "running":
            raise HTTPException(status_code=400, detail="No running session to pause")
        _pause_event.clear()
        _session_state["status"] = "paused"
        await ws_hub.broadcast({"type": "session_paused", "data": {}})
        return {"status": "paused"}

    elif action == "resume":
        if status != "paused":
            raise HTTPException(status_code=400, detail="Session is not paused")
        _pause_event.set()
        _session_state["status"] = "running"
        await ws_hub.broadcast({"type": "session_resumed", "data": {}})
        return {"status": "running"}

    elif action == "force_next_phase":
        if status not in ("running", "paused"):
            raise HTTPException(status_code=400, detail="No active session")
        current_phase = _session_state["phase"]
        if target_phase:
            if target_phase not in _PHASE_ORDER:
                raise HTTPException(status_code=400, detail=f"Invalid target_phase: {target_phase}")
            next_phase = target_phase
        else:
            idx = _PHASE_ORDER.index(current_phase) if current_phase in _PHASE_ORDER else 0
            if idx >= len(_PHASE_ORDER) - 1:
                raise HTTPException(status_code=400, detail="Already in the final phase (done)")
            next_phase = _PHASE_ORDER[idx + 1]
        _session_state["phase"] = next_phase
        # 设置强制阶段标志，让 LangGraph 路由函数在下一个检查点响应
        set_forced_phase(next_phase)
        # 唤醒可能阻塞在调试暂停或用户确认的图执行
        sid = _session_state.get("session_id")
        if sid:
            step_ev = step_events.get(sid)
            if step_ev and step_ev.is_set() is False:
                step_ev.set()
            confirm_ev = confirm_events.get(sid)
            if confirm_ev and confirm_ev.is_set() is False:
                # 预填充确认数据，让 review_topics 能用现有论点直接通过
                if sid not in confirmed_topics_store or not confirmed_topics_store[sid]:
                    sorted_topics = _session_state.get("sorted_topics", [])
                    confirmed_topics_store[sid] = {"topics": sorted_topics, "conv_guidance": ""}
                confirm_ev.set()
        await ws_hub.broadcast({
            "type": "phase_change",
            "data": {"from": current_phase, "to": next_phase, "forced": True},
        })
        return {"status": "phase_changed", "phase": next_phase}

    elif action == "force_stop":
        if status not in ("running", "paused"):
            raise HTTPException(status_code=400, detail="No active session to stop")
        # 取消后台任务
        task = _session_state.get("task")
        if task and not task.done():
            task.cancel()
        # 清理全局状态
        sid = _session_state.get("session_id")
        if sid:
            cleanup_session_global_state(sid)
        _session_state["status"] = "done"
        _pause_event.set()
        await ws_hub.broadcast({"type": "session_force_stopped", "data": {}})
        return {"status": "force_stopped"}

    else:
        raise HTTPException(status_code=400, detail=f"Unknown action: {action}")


@control_router.post("/confirm-topics")
async def confirm_topics(req: ConfirmTopicsRequest):
    """用户确认发散轮论点，触发引擎继续进入标准轮"""
    session_id = req.session_id

    # 检查是否有等待中的确认事件
    if session_id not in confirm_events:
        raise HTTPException(status_code=400, detail="该会话没有等待确认的事件")

    # 如果提供了指导语或维度配置，更新 session 配置
    if req.conv_guidance or req.eval_dimensions:
        if session_id in session_states:
            config = session_states[session_id].get("config", {})
            if req.conv_guidance:
                config["conv_guidance"] = req.conv_guidance
                logger.info(f"[Session {session_id[:8]}] 更新标准轮指导语: {req.conv_guidance[:30]}...")
            if req.eval_dimensions:
                config["eval_dimensions"] = req.eval_dimensions
                logger.info(f"[Session {session_id[:8]}] 更新评分维度: {len(req.eval_dimensions)}个")
            session_states[session_id]["config"] = config
        # 同时更新 _session_state 中的 config
        if req.conv_guidance or req.eval_dimensions:
            current_config = _session_state.get("config", {})
            if isinstance(current_config, dict):
                if req.conv_guidance:
                    current_config["conv_guidance"] = req.conv_guidance
                if req.eval_dimensions:
                    current_config["eval_dimensions"] = req.eval_dimensions
                _session_state["config"] = current_config
    elif not req.eval_dimensions:
        # 用户未提供维度时，从持久化配置加载默认值
        from services.dimension_service import load_default_dimensions
        default_dims = load_default_dimensions()
        if session_id in session_states:
            config = session_states[session_id].get("config", {})
            config["eval_dimensions"] = [d.model_dump() for d in default_dims]
            session_states[session_id]["config"] = config
        current_config = _session_state.get("config", {})
        if isinstance(current_config, dict):
            current_config["eval_dimensions"] = [d.model_dump() for d in default_dims]
            _session_state["config"] = current_config
        logger.info(f"[Session {session_id[:8]}] 使用持久化默认评分维度: {len(default_dims)}个")

    # 将用户确认的论点和指导语写入中间存储，供 review_topics 节点读取
    confirmed_topics_store[session_id] = {
        "topics": req.topics,
        "conv_guidance": req.conv_guidance or "",
    }

    # 触发事件，让等待中的 review_topics 节点继续执行
    event = get_confirm_event(session_id)
    event.set()

    return {"status": "confirmed", "topic_count": len(req.topics)}


@control_router.post("/step")
async def step_session(req: StepRequest):
    # 调试模式下用户点击"下一步"，触发引擎继续执行下一个节点
    session_id = req.session_id

    if session_id not in step_events:
        current_status = _session_state.get("status", "idle")
        if current_status in ("done", "idle"):
            return {"status": "no_pending_step", "reason": "session_ended"}
        raise HTTPException(status_code=400, detail="该会话没有等待步进的事件")

    if req.auto_mode is not None:
        gs = latest_graph_state.get(session_id)
        if gs and isinstance(gs.get("config"), dict):
            gs["config"]["debug_mode"] = not req.auto_mode

    # 动态更新观点数量配置（仅当字段非 None 时更新）
    config_updates = {}
    for field_name in (
        "diverge_max_original", "diverge_max_derivative",
        "deep_cultivate_max_derivative", "deep_cultivate_max_original",
    ):
        val = getattr(req, field_name, None)
        if val is not None:
            config_updates[field_name] = val

    if config_updates:
        # 更新 session_states 中的 config
        if session_id in session_states:
            cfg = session_states[session_id].get("config", {})
            cfg.update(config_updates)
            session_states[session_id]["config"] = cfg
        # 同步更新 _session_state 中的 config
        current_config = _session_state.get("config", {})
        if isinstance(current_config, dict):
            current_config.update(config_updates)
            _session_state["config"] = current_config
        # 同步更新 latest_graph_state 中的 config
        gs = latest_graph_state.get(session_id)
        if gs and isinstance(gs.get("config"), dict):
            gs["config"].update(config_updates)
        logger.info(f"[Session {session_id[:8]}] 更新观点数量配置: {config_updates}")

    event = get_step_event(session_id)
    event.set()
    return {"status": "stepped"}
