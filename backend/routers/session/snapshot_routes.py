"""Snapshot route handlers (save, load, resume, list, delete)."""
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from services.brainstorm_runner import BrainstormRunner
from services.snapshot_service import SnapshotService

from .state import (
    _session_state,
    get_graph_state,
    update_graph_state,
    _get_hooks,
)

logger = logging.getLogger(__name__)

snapshot_router = APIRouter()


# ── Helper functions ────────────────────────────────────────────────────────


def _determine_next_action(graph_state: dict, session_state: dict) -> str:
    """根据当前状态推断下一步应该做什么"""
    phase = graph_state.get("phase", session_state.get("phase", "divergence"))
    waiting = graph_state.get("waiting_for_confirmation", False)
    status = session_state.get("status", "idle")

    # 如果正在等待用户确认论点（发散轮→标准轮过渡）
    if waiting:
        return "waiting_for_topic_confirmation"

    if phase == "divergence":
        div_round = graph_state.get("div_round", 0)
        no_streak = graph_state.get("no_new_ideas_streak", 0)
        max_div_rounds = graph_state.get("config", {}).get("max_div_rounds", 3)
        max_raw_ideas = graph_state.get("config", {}).get("max_raw_ideas", 20)
        kg_node_count = graph_state.get("kg_node_count", 0)

        should_stop = (
            div_round >= max_div_rounds
            or kg_node_count >= max_raw_ideas
            or no_streak >= 2
        )
        if should_stop:
            return "divergence_ending"  # 即将进入论点审查/标准轮过渡
        return "continue_divergence"  # 继续进行发散轮

    elif phase == "convergence":
        queue = graph_state.get("eval_cluster_queue", [])
        idx = graph_state.get("eval_current_cluster_index", 0)

        if idx >= len(queue):
            return "convergence_done"  # 所有簇评估完成
        if not queue:
            return "waiting_for_convergence_setup"  # 等待标准轮初始化
        return "continue_convergence"  # 继续进行标准轮评估

    elif phase == "done":
        return "session_done"

    return "unknown"


def _reconstruct_brainstorm_state(graph_data: dict) -> dict:
    """回退方案：从 _session_state 重构 BrainStormState。"""
    config_data = _session_state.get("config", {})
    return {
        "session_id": _session_state.get("session_id", ""),
        "topic": config_data.get("topic", ""),
        "topic_description": config_data.get("topic_description", ""),
        "round": 0,
        "mode": _session_state.get("current_mode", "diverge"),
        "phase": _session_state.get("phase", "divergence"),
        "is_paused": _session_state.get("status") == "paused",
        "agents_div": [],
        "agents_conv": [],
        "knowledge_graph": graph_data,
        "current_speeches": [],
        "config": config_data,
        "last_graph_changes": {"new_nodes": [], "new_edges": []},
        "sorted_topics": _session_state.get("sorted_topics", []),
        "current_macro_index": _session_state.get("current_macro_index", 0),
        "current_micro_round": _session_state.get("current_micro_round", 0),
        "div_round": 0,
        "no_new_ideas_streak": 0,
        "diverge_speech_history": [],
        "waiting_for_confirmation": False,
        "confirmed_topics": [],
        "eval_cluster_queue": [],
        "eval_current_cluster_index": 0,
        "eval_cluster_speeches": [],
        "eval_cluster_scores": [],
        "eval_cluster_abstractions": [],
        "eval_representative_nodes": [],
        "eval_dimension_speech_history": {},
    }


def _restore_session_state_from_snapshot(state: dict) -> None:
    """从快照恢复 _session_state 和 Agent 列表。"""
    config_data = state.get("config", {})
    _session_state["status"] = "paused"
    _session_state["current_round"] = state.get("round", 0)
    _session_state["current_mode"] = state.get("mode", "diverge")
    _session_state["phase"] = state.get("phase", "divergence")
    _session_state["config"] = config_data
    _session_state["sorted_topics"] = state.get("sorted_topics", [])
    _session_state["current_macro_index"] = state.get("current_macro_index", 0)
    _session_state["current_micro_round"] = state.get("current_micro_round", 0)

    from services.brainstorm_runner import BrainstormRunner
    agents_div_data = state.get("agents_div", [])
    agents_conv_data = state.get("agents_conv", [])
    if agents_div_data:
        _session_state["session_agents_div"] = [
            BrainstormRunner._agent_frontend_dict(a) for a in agents_div_data
        ]
    if agents_conv_data:
        _session_state["session_agents_conv"] = [
            BrainstormRunner._agent_frontend_dict(a) for a in agents_conv_data
        ]


def _build_snapshot_load_response(req, state: dict, meta: dict, next_action: str) -> dict:
    """构建快照加载响应。"""
    config_data = state.get("config", {})
    state_summary = meta.get("state_summary", {})
    next_action_descriptions = {
        "continue_divergence": "继续进行发散轮，点击「下一步」开始新一轮发散",
        "divergence_ending": "发散轮即将结束，即将进入论点审查环节",
        "waiting_for_topic_confirmation": "请审查并确认/编辑发散轮生成的论点列表",
        "continue_convergence": "继续进行标准轮评估，点击「下一步」继续评估当前论点",
        "convergence_done": "所有论点评估完成，会话即将结束",
        "waiting_for_convergence_setup": "请先启动标准轮（从知识图谱加载论点）",
        "session_done": "会话已完成",
        "unknown": "状态不明确，请重新启动会话",
    }
    return {
        "status": "ok",
        "message": f"快照已加载: {req.snapshot_name}",
        "snapshot_meta": meta,
        "next_action": next_action,
        "next_action_hint": next_action_descriptions.get(next_action, "未知状态"),
        "session_state": {
            "session_id": req.session_id,
            "phase": state.get("phase"),
            "div_round": state_summary.get("div_round", 0),
            "round": state.get("round", 0),
            "topic": config_data.get("topic", state.get("topic", "")),
            "current_macro_index": state_summary.get("current_macro_index", 0),
            "current_micro_round": state_summary.get("current_micro_round", 0),
            "eval_current_cluster_index": state_summary.get("eval_current_cluster_index", 0),
            "eval_cluster_queue_length": state_summary.get("eval_cluster_queue_length", 0),
        },
    }


# ── Request models ──────────────────────────────────────────────────────────


class SnapshotSaveRequest(BaseModel):
    """保存快照请求"""
    session_id: str
    snapshot_name: str = ""  # 可选，默认为时间戳


class SnapshotLoadRequest(BaseModel):
    """加载快照请求"""
    session_id: str
    snapshot_name: str


class SnapshotResumeRequest(BaseModel):
    """从快照恢复（重启图执行）请求"""
    session_id: str
    snapshot_name: str


# ── Routes ──────────────────────────────────────────────────────────────────


@snapshot_router.post("/snapshot/save")
async def save_snapshot(req: SnapshotSaveRequest):
    """保存当前会话的完整快照（调试模式）"""
    from config import app_config
    from services.log_service import get_session_log_offsets, read_jsonl_from_offset
    from services.persist_service import PersistService

    # 检查会话状态
    if _session_state.get("session_id") != req.session_id:
        raise HTTPException(status_code=400, detail="会话ID不匹配")

    if _session_state.get("status") not in ("running", "paused"):
        raise HTTPException(status_code=400, detail="会话未运行或已暂停")

    # 初始化服务
    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
    snapshot_service = SnapshotService()

    try:
        # 1. 读取知识图谱
        graph = await persist.load_graph()
        graph_data = graph.model_dump() if graph else {}

        # 2. 读取本次会话的 LLM 调用历史（通过偏移量隔离）
        offsets = get_session_log_offsets()
        llm_log_path = app_config.LLM_LOG_PATH
        llm_start = offsets.get("llm_calls", 0)
        llm_calls = read_jsonl_from_offset(llm_log_path, llm_start)

        # 3. 读取本次会话的行动日志（通过偏移量隔离）
        action_start = offsets.get("action_log", 0)
        action_log = read_jsonl_from_offset(app_config.ACTION_LOG_PATH, action_start)

        # 4. 获取当前 BrainStormState
        graph_st = get_graph_state(req.session_id)
        brain_storm_state = dict(graph_st) if graph_st else _reconstruct_brainstorm_state(graph_data)

        # 5. 推断下一步动作
        next_action = _determine_next_action(brain_storm_state, _session_state)

        # 6. 保存快照
        snapshot_dir = await snapshot_service.save_snapshot(
            session_id=req.session_id,
            brain_storm_state=brain_storm_state,
            graph_data=graph_data,
            llm_calls=llm_calls,
            action_log=action_log,
            snapshot_name=req.snapshot_name,
            next_action=next_action,
        )

        logger.info(f"Snapshot saved: {snapshot_dir}, next_action: {next_action}")
        return {
            "status": "ok",
            "message": f"快照已保存: {req.snapshot_name or '（自动生成名称）'}",
            "snapshot_dir": snapshot_dir,
            "next_action": next_action,
        }
    except (OSError, ValueError, KeyError, TypeError) as e:
        logger.error(f"Failed to save snapshot: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"保存快照失败: {str(e)}")


@snapshot_router.post("/snapshot/load")
async def load_snapshot(req: SnapshotLoadRequest):
    """加载快照并恢复会话（调试模式）"""
    from config import app_config
    from services.persist_service import PersistService

    if _session_state.get("status") in ("running", "paused"):
        raise HTTPException(status_code=400, detail="请先停止当前会话（/quit）再加载快照")

    snapshot_service = SnapshotService()

    try:
        snapshot = await snapshot_service.load_snapshot(
            session_id=req.session_id, snapshot_name=req.snapshot_name,
        )
        if not snapshot:
            raise HTTPException(status_code=404, detail="快照不存在")

        state = snapshot["state"]
        graph_data = snapshot["graph"]
        meta = snapshot["meta"]
        next_action = meta.get("next_action", "")
        state_summary = meta.get("state_summary", {})

        logger.info(f"Snapshot loaded: {req.snapshot_name}")
        logger.info(
            f"  Phase: {state.get('phase')}, div_round: {state_summary.get('div_round', 0)}, "
            f"macro_index: {state_summary.get('current_macro_index', 0)}, "
            f"micro_round: {state_summary.get('current_micro_round', 0)}"
        )
        logger.info(f"  LLM calls: {len(snapshot['llm_calls'])}, Actions: {len(snapshot['action_log'])}")

        # 恢复知识图谱
        persist = PersistService(
            graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
            agents_state_path=app_config.AGENTS_STATE_PATH,
            session_meta_path=app_config.SESSION_META_PATH,
        )
        from models.graph_models import KnowledgeGraph
        await persist.save_graph(KnowledgeGraph(**graph_data))

        # 恢复 BrainStormState 到 latest_graph_state
        update_graph_state(req.session_id, state)

        # 恢复会话状态
        _session_state["session_id"] = req.session_id
        _restore_session_state_from_snapshot(state)

        return _build_snapshot_load_response(req, state, meta, next_action)
    except HTTPException:
        raise
    except (OSError, ValueError, KeyError, TypeError) as e:
        logger.error(f"Failed to load snapshot: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"加载快照失败: {str(e)}")


@snapshot_router.post("/snapshot/resume")
async def resume_from_snapshot(req: SnapshotResumeRequest, background_tasks: BackgroundTasks):
    """
    从已加载的快照重启图执行。
    流程：先调用 load_snapshot 加载状态，然后以该状态为初始状态启动 graph.ainvoke。
    """
    if _session_state.get("status") == "running":
        raise HTTPException(status_code=400, detail="请先停止当前会话（/quit）再恢复快照")

    try:
        result = await BrainstormRunner.resume_and_run(
            req.session_id, req.snapshot_name, _session_state, _get_hooks(),
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    return result


@snapshot_router.get("/snapshot/list")
async def list_snapshots(session_id: str = ""):
    """列出所有快照"""
    snapshot_service = SnapshotService()
    try:
        snapshots = await snapshot_service.list_snapshots(session_id)
        return {
            "status": "ok",
            "snapshots": snapshots,
            "count": len(snapshots),
        }
    except (OSError, IOError) as e:
        logger.error(f"Failed to list snapshots: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"列出快照失败: {str(e)}")


@snapshot_router.delete("/snapshot/delete")
async def delete_snapshot(session_id: str, snapshot_name: str):
    """删除快照"""
    snapshot_service = SnapshotService()
    try:
        success = await snapshot_service.delete_snapshot(session_id, snapshot_name)
        if success:
            return {"status": "ok", "message": f"快照已删除: {snapshot_name}"}
        else:
            raise HTTPException(status_code=404, detail="快照不存在")
    except HTTPException:
        raise
    except (OSError, IOError) as e:
        logger.error(f"Failed to delete snapshot: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"删除快照失败: {str(e)}")
