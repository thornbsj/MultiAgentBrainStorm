"""FastAPI route handlers for the session package — CRUD & lifecycle."""
import asyncio
import logging
import uuid
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from models.session import SessionConfig
from services.brainstorm_runner import BrainstormRunner

from .state import (
    _session_state,
    _pause_event,
    confirm_events,
    step_events,
    get_graph_state,
    cleanup_session_global_state,
    _validate_agent_dimension_keys,
    _get_hooks,
)
from .control_routes import control_router
from .snapshot_routes import snapshot_router

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/session", tags=["session"])
router.include_router(control_router)
router.include_router(snapshot_router)


# ── Helpers ─────────────────────────────────────────────────────────────────


def get_session_state() -> dict:
    """获取当前会话状态。

    运行中的会话优先从 latest_graph_state（LangGraph 实时状态）读取，
    避免 _session_state 在图执行期间过期。
    """
    sid = _session_state.get("session_id")
    status = _session_state["status"]
    gs = get_graph_state(sid) if sid else None

    # ── waiting_for_confirmation：交叉校验 confirm_events ──
    waiting = False
    if gs and gs.get("waiting_for_confirmation"):
        event = confirm_events.get(sid)
        if event is not None and not event.is_set():
            waiting = True

    # ── debug_step_waiting：调试模式下是否暂停等待用户点击"下一步" ──
    debug_step_waiting = False
    if status == "running" and sid and sid in step_events:
        if not step_events[sid].is_set():
            debug_step_waiting = True

    # ── 运行中从 latest_graph_state 读取关键字段 ──
    if gs and status in ("running", "paused"):
        return {
            "status": status,
            "session_id": sid,
            "current_round": _session_state["current_round"],
            "current_mode": _session_state["current_mode"],
            "config": _session_state["config"],
            "phase": gs.get("phase", _session_state["phase"]),
            "current_macro_index": gs.get("current_macro_index", _session_state["current_macro_index"]),
            "current_micro_round": gs.get("current_micro_round", _session_state["current_micro_round"]),
            "sorted_topics": gs.get("sorted_topics", _session_state["sorted_topics"]),
            "waiting_for_confirmation": waiting,
            "debug_step_waiting": debug_step_waiting,
        }

    return {
        "status": status,
        "session_id": sid,
        "current_round": _session_state["current_round"],
        "current_mode": _session_state["current_mode"],
        "config": _session_state["config"],
        "phase": _session_state["phase"],
        "current_macro_index": _session_state["current_macro_index"],
        "current_micro_round": _session_state["current_micro_round"],
        "sorted_topics": _session_state["sorted_topics"],
        "waiting_for_confirmation": waiting,
        "debug_step_waiting": debug_step_waiting,
    }


async def _run_brainstorm(session_id: str, config: SessionConfig):
    """后台运行LangGraph状态机"""
    await BrainstormRunner.run_diverge(session_id, config, _session_state, _get_hooks())


# ── Query routes ────────────────────────────────────────────────────────────


@router.get("")
async def get_session():
    """获取当前会话状态"""
    return get_session_state()


@router.get("/agents")
async def get_session_agents():
    """获取当前会话实际参与的 Agent 列表（用于页面刷新恢复）

    会话运行时返回会话参与者，非运行状态返回空列表。
    """
    if _session_state["status"] not in ("running", "paused"):
        return {"divergence": [], "convergence": []}

    return {
        "divergence": _session_state.get("session_agents_div", []),
        "convergence": _session_state.get("session_agents_conv", []),
    }


@router.get("/llm-calls")
async def get_session_llm_calls():
    """获取当前会话的 LLM 调用日志（仅本次会话，不含历史会话）"""
    from config import app_config
    from services.log_service import get_session_log_offsets, read_jsonl_from_offset

    offsets = get_session_log_offsets()
    start = offsets.get("llm_calls", 0)
    records = read_jsonl_from_offset(app_config.LLM_LOG_PATH, start)
    return records


# ── Start / create routes ──────────────────────────────────────────────────


class StartConvergenceRequest(BaseModel):
    topic: Optional[str] = None
    debug_mode: bool = False
    eval_strategy: str = "top_down"
    max_eval_rounds_per_node: int = 5
    eval_feasibility_threshold: float = 0.5
    agent_ids_conv: list[str] = []
    graph_path: Optional[str] = None  # 可选：指定知识图谱文件路径
    eval_traversal_order: str = "bottom_up"  # 遍历顺序："bottom_up"(从下往上) | "top_down"(从上往下)
    conv_guidance: str = ""  # 标准轮大方向指导语（可选）
    eval_dimensions: list = []  # 评分维度配置（可选）
    enable_explicit_cache: bool = True  # DashScope 显式缓存


def _validate_and_load_graph(graph_path: str, req) -> dict:
    """验证图谱路径合法性并加载图谱 JSON 数据。"""
    import json
    import os
    from config import app_config
    from pathlib import Path

    if not os.path.exists(graph_path):
        if req.graph_path:
            raise HTTPException(status_code=404, detail=f"指定的知识图谱文件不存在: {req.graph_path}")
        raise HTTPException(status_code=404, detail="knowledge_graph.json 不存在，请上传知识图谱或先进行一次发散轮")

    if req.graph_path:
        resolved = Path(graph_path).resolve()
        allowed_dirs = [
            Path(app_config.DATA_DIR).resolve(),
            Path(app_config.GRAPH_BACKUPS_DIR).resolve(),
        ]
        allowed_files = [Path(app_config.KNOWLEDGE_GRAPH_PATH).resolve()]
        in_allowed_dir = any(resolved.is_relative_to(d) for d in allowed_dirs)
        if not in_allowed_dir and resolved not in allowed_files:
            raise HTTPException(status_code=400, detail=f"知识图谱路径必须在 data/ 目录下: {req.graph_path}")

    with open(graph_path, "r", encoding="utf-8") as f:
        graph_data = json.load(f)

    if not graph_data.get("nodes"):
        raise HTTPException(status_code=400, detail="知识图谱为空，无法进入标准轮")

    return graph_data


def _extract_and_sort_topics(graph_data: dict, eval_traversal_order: str):
    """从图谱提取 subtopic 论点，计算深度并排序，返回 (sorted_topics, completed_topics)。"""
    subtopic_nodes = [
        n for n in graph_data["nodes"]
        if n.get("type") == "subtopic" and not n.get("host_quotes")
    ]
    if not subtopic_nodes:
        raise HTTPException(status_code=400, detail="知识图谱中没有可评估的 Agent 论点，无法进入标准轮")

    all_topics = []
    completed_topics = []
    for n in subtopic_nodes:
        topic_data = {
            "id": n["id"],
            "label": n["label"],
            "description": n.get("description", ""),
            "created_at": n.get("created_at", ""),
            "source_agents": [q.get("agent_name", "") for q in n.get("raw_quotes", [])],
            "div_round": n.get("div_round", 0),
        }
        if n.get("eval_status") == "completed":
            completed_topics.append(topic_data)
            logger.info(f"[convergence] 跳过已完成论点: {n['label']}")
        else:
            all_topics.append(topic_data)

    # 基于图谱深度排序
    nodes_dict = {n["id"]: n for n in graph_data["nodes"]}
    depth_memo: dict = {}
    for topic in all_topics + completed_topics:
        topic["depth"] = _calculate_node_depth(topic["id"], nodes_dict, depth_memo)

    reverse_order = eval_traversal_order == "bottom_up"
    all_topics.sort(key=lambda t: (t.get("depth", 0), t.get("created_at", "")), reverse=reverse_order)
    completed_topics.sort(key=lambda t: (t.get("depth", 0), t.get("created_at", "")), reverse=reverse_order)

    if completed_topics:
        logger.info(f"[convergence] 已跳过 {len(completed_topics)} 个已完成论点，待评估 {len(all_topics)} 个")
    logger.info(f"[convergence] 遍历顺序: {eval_traversal_order} ({'从下往上(叶→父)' if reverse_order else '从上往下(父→叶)'})")

    return all_topics, completed_topics


def _calculate_node_depth(node_id: str, nodes_dict: dict, memo: dict) -> int:
    """计算节点在图谱中的深度（topic_root=0）。"""
    if node_id in memo:
        return memo[node_id]
    node = nodes_dict.get(node_id)
    if not node:
        return 0
    parent_ids = node.get("parent_ids", [])
    if not parent_ids:
        memo[node_id] = 0
        return 0
    max_parent_depth = max(
        _calculate_node_depth(pid, nodes_dict, memo) for pid in parent_ids
    )
    depth = max_parent_depth + 1
    memo[node_id] = depth
    return depth


def _resolve_convergence_dimensions(req) -> list:
    """解析并校验标准轮评价维度，返回 EvalDimension 列表。"""
    from config import app_config as _app_cfg
    from loaders.config_loader import load_all_agents as _load_all
    from models.agent import AgentState as _AS
    from models.session import EvalDimension

    eval_dims = None
    if req.eval_dimensions:
        eval_dims = [
            EvalDimension(**d) if isinstance(d, dict) else d
            for d in req.eval_dimensions
        ]
    if not eval_dims:
        from services.dimension_service import load_default_dimensions
        eval_dims = load_default_dimensions()

    _metas = _load_all(_app_cfg.AGENTS_CONV_DIR)
    _conv_data = [_AS.from_meta(m).model_dump() for m in _metas
                  if not req.agent_ids_conv or m.id in req.agent_ids_conv]
    _validate_agent_dimension_keys(eval_dims, _conv_data)
    return eval_dims


@router.post("/start-convergence")
async def start_convergence(req: StartConvergenceRequest, background_tasks: BackgroundTasks):
    """
    读取知识图谱（默认 knowledge_graph.json 或通过 graph_path 指定），
    提取其中的 subtopic 节点作为待评估论点，直接进入标准轮（convergence phase）。
    如果提供了图谱，topic 可省略（将从图谱中自动提取）。
    """
    from config import app_config

    if _session_state["status"] == "running":
        raise HTTPException(status_code=409, detail="Session already running")

    # 清理上一个会话的残留全局状态
    old_session_id = _session_state.get("session_id")
    if old_session_id:
        cleanup_session_global_state(old_session_id)

    # 确定图谱来源并加载
    graph_path = req.graph_path if req.graph_path else app_config.KNOWLEDGE_GRAPH_PATH
    graph_data = _validate_and_load_graph(graph_path, req)

    # 提取论点并排序
    sorted_topics, completed_topics = _extract_and_sort_topics(
        graph_data, req.eval_traversal_order
    )

    # 如果未提供 topic，从图谱的 topic 类型节点中提取
    topic = req.topic
    if not topic:
        topic_nodes = [n for n in graph_data["nodes"] if n.get("type") == "topic"]
        topic = topic_nodes[0].get("label", "未命名主题") if topic_nodes else "未命名主题"

    # 解析评价维度
    eval_dims = _resolve_convergence_dimensions(req)

    session_id = str(uuid.uuid4())
    session_config = SessionConfig(
        topic=topic,
        topic_description="",
        conv_guidance=req.conv_guidance,
        debug_mode=req.debug_mode,
        enable_diverge_mode=False,
        eval_strategy=req.eval_strategy,
        eval_traversal_order=req.eval_traversal_order,
        max_eval_rounds_per_node=req.max_eval_rounds_per_node,
        eval_feasibility_threshold=req.eval_feasibility_threshold,
        eval_dimensions=eval_dims,
        enable_explicit_cache=req.enable_explicit_cache,
    )

    _session_state["session_id"] = session_id
    _session_state["config"] = session_config.model_dump()
    _session_state["current_round"] = 0
    _session_state["current_mode"] = "standard"
    _session_state["phase"] = "convergence"
    _session_state["sorted_topics"] = sorted_topics
    _session_state["current_macro_index"] = 0
    _session_state["current_micro_round"] = 0
    _pause_event.set()

    # 启动后台任务 — 直接进入 convergence
    task = asyncio.create_task(_run_brainstorm_convergence(
        session_id, session_config, graph_data, sorted_topics,
        agent_ids_conv=req.agent_ids_conv,
        completed_topics=completed_topics,
        eval_traversal_order=req.eval_traversal_order,
    ))
    def _task_done_cb(t):
        try:
            t.result()
        except (RuntimeError, ConnectionError, OSError, ValueError, KeyError, TypeError) as e:
            logger.error(f"task EXCEPTION: {e}")
    task.add_done_callback(_task_done_cb)
    _session_state["task"] = task
    return {"session_id": session_id, "status": "started", "topic_count": len(sorted_topics), "topic": topic}


async def _run_brainstorm_convergence(session_id: str, config: SessionConfig, graph_data: dict, sorted_topics: list, agent_ids_conv: list = None, completed_topics: list = None, eval_traversal_order: str = "bottom_up"):
    """
    后台运行 LangGraph 状态机，直接进入 convergence phase。
    跳过 divergence，从 phase_router -> convergence 开始。
    """
    await BrainstormRunner.run_convergence(
        session_id, config, graph_data, sorted_topics,
        agent_ids_conv=agent_ids_conv,
        completed_topics=completed_topics,
        eval_traversal_order=eval_traversal_order,
        session_state=_session_state,
        hooks=_get_hooks(),
    )


@router.post("/start")
async def start_session(config: SessionConfig, background_tasks: BackgroundTasks):
    """启动新的头脑风暴会话"""
    if _session_state["status"] == "running":
        raise HTTPException(status_code=409, detail="Session already running")

    # 清理上一个会话的残留全局状态
    old_session_id = _session_state.get("session_id")
    if old_session_id:
        cleanup_session_global_state(old_session_id)

    # 如果未指定评价维度，从持久化配置加载默认值
    if not config.eval_dimensions:
        from services.dimension_service import load_default_dimensions
        config.eval_dimensions = load_default_dimensions()

    # 校验标准轮 Agent 的 eval_dimension_keys 是否与当前评价维度匹配
    from config import app_config as _app_cfg
    from loaders.config_loader import load_all_agents
    from models.agent import AgentState as _AgentState
    _metas_conv = load_all_agents(_app_cfg.AGENTS_CONV_DIR)
    _conv_data = [_AgentState.from_meta(m).model_dump() for m in _metas_conv]
    _validate_agent_dimension_keys(config.eval_dimensions, _conv_data)

    session_id = str(uuid.uuid4())
    _session_state["session_id"] = session_id
    _session_state["config"] = config.model_dump()
    _session_state["current_round"] = 0
    _session_state["current_mode"] = "diverge" if config.enable_diverge_mode else "standard"
    _pause_event.set()

    task = asyncio.create_task(_run_brainstorm(session_id, config))
    _session_state["task"] = task
    return {"session_id": session_id, "status": "started"}


# ── Reset ───────────────────────────────────────────────────────────────────


@router.post("/reset")
async def reset_session():
    """重置会话状态"""
    # 取消正在运行的后台任务，防止继续消耗 token
    task = _session_state.get("task")
    if task and not task.done():
        task.cancel()
    # 清理当前会话的全局状态
    old_session_id = _session_state.get("session_id")
    if old_session_id:
        cleanup_session_global_state(old_session_id)
    _session_state["status"] = "idle"
    _session_state["session_id"] = None
    _session_state["config"] = None
    _session_state["current_round"] = 0
    _session_state["phase"] = "divergence"
    _session_state["current_macro_index"] = 0
    _session_state["current_micro_round"] = 0
    _session_state.pop("session_agents_div", None)
    _session_state.pop("session_agents_conv", None)
    _session_state["sorted_topics"] = []
    _pause_event.set()
    return {"status": "reset"}


# ── Auto-generation API ─────────────────────────────────────────────────────


class GenerateDescriptionRequest(BaseModel):
    topic: str


class GenerateWarmStartRequest(BaseModel):
    topic: str
    topic_description: str = ""


@router.post("/generate-description")
async def generate_description(req: GenerateDescriptionRequest):
    """基于主题自动生成主题描述"""
    from config import app_config
    from services.llm_service import DashScopeLLMService
    from services.agent_generator_service import AgentGeneratorService

    llm = DashScopeLLMService(
        api_key=app_config.DASHSCOPE_API_KEY,
        model=app_config.DASHSCOPE_MODEL,
        timeout=app_config.LLM_TIMEOUT,
        log_path=app_config.LLM_LOG_PATH,
    )
    service = AgentGeneratorService(llm)
    try:
        description = await service.generate_topic_description(req.topic)
        return {"description": description}
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/generate-warm-start")
async def generate_warm_start(req: GenerateWarmStartRequest):
    """基于主题和已有描述自动生成热启动思维锚点"""
    from config import app_config
    from services.llm_service import DashScopeLLMService
    from services.agent_generator_service import AgentGeneratorService

    llm = DashScopeLLMService(
        api_key=app_config.DASHSCOPE_API_KEY,
        model=app_config.DASHSCOPE_MODEL,
        timeout=app_config.LLM_TIMEOUT,
        log_path=app_config.LLM_LOG_PATH,
    )
    service = AgentGeneratorService(llm)
    try:
        warm_start_anchors = await service.generate_warm_start(
            req.topic, req.topic_description
        )
        return {"warm_start_anchors": warm_start_anchors}
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))
