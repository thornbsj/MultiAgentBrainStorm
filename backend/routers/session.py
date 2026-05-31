"""会话控制路由"""
import asyncio
import logging
import uuid
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from models.agent import AgentState
from models.session import SessionConfig
from services.snapshot_service import SnapshotService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/session", tags=["session"])

# 全局会话状态（简单单例，生产可用Redis等替代）
_session_state = {
    "status": "idle",  # idle | running | paused | done
    "session_id": None,
    "config": None,
    "current_round": 0,
    "current_mode": "diverge",
    "task": None,
    # ── 三阶段流程扩展字段 ──
    "phase": "divergence",           # divergence | convergence | verdict
    "current_macro_index": 0,
    "current_micro_round": 0,
    "sorted_topics": [],
    "final_verdicts": [],
}

_pause_event = asyncio.Event()
_pause_event.set()  # 默认不暂停

# 用于发散轮→标准轮过渡时的用户确认同步
confirm_events: dict[str, asyncio.Event] = {}


def get_confirm_event(session_id: str) -> asyncio.Event:
    """获取或创建指定会话的确认事件"""
    if session_id not in confirm_events:
        confirm_events[session_id] = asyncio.Event()
    return confirm_events[session_id]


# 临时存储用户确认的论点数据和指导语，供 review_topics 节点读取
confirmed_topics_store: dict[str, dict] = {}


def get_confirmed_topics(session_id: str) -> dict:
    """获取并清除用户确认的论点数据（返回 {topics: list, conv_guidance: str}）"""
    return confirmed_topics_store.pop(session_id, {})


# 用于调试模式下每轮结束后的暂停同步
step_events: dict[str, asyncio.Event] = {}


def get_step_event(session_id: str) -> asyncio.Event:
    """获取或创建指定会话的调试步进事件"""
    if session_id not in step_events:
        step_events[session_id] = asyncio.Event()
    return step_events[session_id]


def clear_step_event(session_id: str):
    """清除指定会话的调试步进事件"""
    step_events.pop(session_id, None)


# 用于保存 LangGraph 运行时的完整状态（供快照保存使用）
# 在 _debug_step_gate 暂停时和 ainvoke 结束后更新
latest_graph_state: dict[str, dict] = {}


def update_graph_state(session_id: str, state: dict):
    """更新指定会话的最新 LangGraph 状态"""
    latest_graph_state[session_id] = state


def get_graph_state(session_id: str) -> dict | None:
    """获取指定会话的最新 LangGraph 状态"""
    return latest_graph_state.get(session_id)


def clear_graph_state(session_id: str):
    """清除指定会话的 LangGraph 状态缓存"""
    latest_graph_state.pop(session_id, None)


def cleanup_session_global_state(session_id: str):
    """清理指定会话的所有全局状态（用于会话结束或重置时）"""
    confirm_events.pop(session_id, None)
    step_events.pop(session_id, None)
    confirmed_topics_store.pop(session_id, None)
    latest_graph_state.pop(session_id, None)
    session_states.pop(session_id, None)


# 用于跨节点通信的会话状态存储（如 confirm-topics 等）
session_states: dict[str, dict] = {}


def get_session_state() -> dict:
    # 从最新 graph state 中获取 waiting_for_confirmation
    sid = _session_state.get("session_id")
    waiting = False
    if sid:
        gs = get_graph_state(sid)
        if gs:
            waiting = gs.get("waiting_for_confirmation", False)
    return {
        "status": _session_state["status"],
        "session_id": _session_state["session_id"],
        "current_round": _session_state["current_round"],
        "current_mode": _session_state["current_mode"],
        "config": _session_state["config"],
        "phase": _session_state["phase"],
        "current_macro_index": _session_state["current_macro_index"],
        "current_micro_round": _session_state["current_micro_round"],
        "sorted_topics": _session_state["sorted_topics"],
        "final_verdicts": _session_state["final_verdicts"],
        "waiting_for_confirmation": waiting,
    }


async def _run_brainstorm(session_id: str, config: SessionConfig):
    """后台运行LangGraph状态机"""
    from config import app_config
    from engine.graph import create_brainstorm_graph
    from engine.state import make_initial_state
    from loaders.config_loader import (
        get_agent_dir,
        load_all_agents,
        load_skills_manifest,
    )
    from services.conclusion_merger import ConclusionMerger
    from services.knowledge_graph import KnowledgeGraphService
    from services.llm_service import DashScopeLLMService
    from services.log_service import LogService
    from services.persist_service import PersistService
    from ws.hub import manager as ws_hub

    app_config.ensure_dirs()

    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
    log = LogService(app_config.ACTION_LOG_PATH, app_config.REJECTED_LOG_PATH, app_config.TOOL_CALLS_LOG_PATH)
    llm = DashScopeLLMService(
        api_key=app_config.DASHSCOPE_API_KEY,
        model=app_config.DASHSCOPE_MODEL,
        timeout=app_config.LLM_TIMEOUT,
        log_path=app_config.LLM_LOG_PATH,
        ws_hub=ws_hub,
    )
    merger = ConclusionMerger(embedding_model=app_config.DASHSCOPE_EMBEDDING_MODEL)
    kg = KnowledgeGraphService(persist)
    await kg.initialize(config.topic)

    # ── 加载发散轮和标准轮 Agent（两个独立目录）──
    metas_div = load_all_agents(app_config.AGENTS_DIV_DIR)
    metas_conv = load_all_agents(app_config.AGENTS_CONV_DIR)

    def prepare_agent(meta, agents_dir):
        agent_dir = get_agent_dir(agents_dir, meta.id)
        if not agent_dir:
            return AgentState.from_meta(meta).model_dump()

        manifest = load_skills_manifest(agent_dir)

        # skills_text 留空，由主对话中的 Function Tool 按需读取
        state = AgentState.from_meta(
            meta, agent_dir=agent_dir, skills_manifest=manifest, skills_text=""
        )
        return state.model_dump()

    # 根据前端勾选过滤 Agent（如果列表为空则使用目录下所有 Agent）
    agent_ids_div = set(config.agent_ids_div) if config.agent_ids_div else None
    agent_ids_conv = set(config.agent_ids_conv) if config.agent_ids_conv else None

    agents_div_data = [
        prepare_agent(m, app_config.AGENTS_DIV_DIR)
        for m in metas_div
        if agent_ids_div is None or m.id in agent_ids_div
    ]
    agents_conv_data = [
        prepare_agent(m, app_config.AGENTS_CONV_DIR)
        for m in metas_conv
        if agent_ids_conv is None or m.id in agent_ids_conv
    ]

    await ws_hub.broadcast({
        "type": "skills_ready",
        "data": {
            "message": "技能清单已加载，头脑风暴即将开始",
            "agents_div": [{"id": a["id"], "name": a["name"]} for a in agents_div_data],
            "agents_conv": [{"id": a["id"], "name": a["name"]} for a in agents_conv_data],
        },
    })

    graph = create_brainstorm_graph(llm, ws_hub, kg, log, persist, merger)
    initial_state = make_initial_state(session_id, config.topic, agents_div_data, agents_conv_data, config.model_dump())

    # 清理上一会话遗留的调试步进事件
    clear_step_event(session_id)

    _session_state["status"] = "running"
    _session_state["current_round"] = 0
    _session_state["phase"] = "divergence"
    _session_state["sorted_topics"] = []
    _session_state["current_macro_index"] = 0
    _session_state["current_micro_round"] = 0
    _session_state["final_verdicts"] = []

    try:
        final_state = await graph.ainvoke(initial_state)
        # 保存最终状态到全局缓存，供快照保存使用
        update_graph_state(session_id, dict(final_state))
        _session_state["status"] = "done"
        _session_state["current_round"] = final_state.get("round", 0)
        _session_state["phase"] = final_state.get("phase", "done")
        _session_state["sorted_topics"] = final_state.get("sorted_topics", [])
        _session_state["current_macro_index"] = final_state.get("current_macro_index", 0)
        _session_state["current_micro_round"] = final_state.get("current_micro_round", 0)
        _session_state["final_verdicts"] = final_state.get("final_verdicts", [])
        # 会话完成后清理同步事件（保留 graph_state 供快照使用）
        confirm_events.pop(session_id, None)
        step_events.pop(session_id, None)
        confirmed_topics_store.pop(session_id, None)
        session_states.pop(session_id, None)
    except asyncio.CancelledError:
        _session_state["status"] = "idle"
        cleanup_session_global_state(session_id)
    except Exception as e:
        _session_state["status"] = "idle"
        cleanup_session_global_state(session_id)
        await ws_hub.broadcast({"type": "error", "data": {"message": str(e)}})
        raise


@router.get("")
async def get_session():
    """获取当前会话状态"""
    return get_session_state()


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


@router.post("/start-convergence")
async def start_convergence(req: StartConvergenceRequest, background_tasks: BackgroundTasks):
    """
    读取知识图谱（默认 knowledge_graph.json 或通过 graph_path 指定），
    提取其中的 subtopic 节点作为待评估论点，直接进入标准轮（convergence phase）。
    如果提供了图谱，topic 可省略（将从图谱中自动提取）。
    """
    import json
    import os

    from config import app_config
    from engine.graph import create_brainstorm_graph
    from engine.state import make_initial_state
    from loaders.config_loader import (
        get_agent_dir,
        load_all_agents,
        load_skills_manifest,
    )
    from models.agent import AgentState
    from services.conclusion_merger import ConclusionMerger
    from services.knowledge_graph import KnowledgeGraphService
    from services.llm_service import DashScopeLLMService
    from services.log_service import LogService
    from services.persist_service import PersistService
    from ws.hub import manager as ws_hub

    if _session_state["status"] == "running":
        raise HTTPException(status_code=409, detail="Session already running")

    # 清理上一个会话的残留全局状态
    old_session_id = _session_state.get("session_id")
    if old_session_id:
        cleanup_session_global_state(old_session_id)

    # 确定图谱来源：req.graph_path 或默认路径
    graph_path = req.graph_path if req.graph_path else app_config.KNOWLEDGE_GRAPH_PATH
    if not os.path.exists(graph_path):
        if req.graph_path:
            raise HTTPException(status_code=404, detail=f"指定的知识图谱文件不存在: {req.graph_path}")
        raise HTTPException(status_code=404, detail="knowledge_graph.json 不存在，请上传知识图谱或先进行一次发散轮")

    with open(graph_path, "r", encoding="utf-8") as f:
        graph_data = json.load(f)

    if not graph_data.get("nodes"):
        raise HTTPException(status_code=400, detail="知识图谱为空，无法进入标准轮")

    # 从图谱中提取 subtopic 节点作为 sorted_topics；排除 host 在发散轮提炼的概括节点（host_quotes 非空）
    subtopic_nodes = [
        n for n in graph_data["nodes"]
        if n.get("type") == "subtopic" and not n.get("host_quotes")
    ]
    if not subtopic_nodes:
        raise HTTPException(status_code=400, detail="知识图谱中没有可评估的 Agent 论点，无法进入标准轮")

    # 过滤掉已完成的论点（用于崩溃恢复）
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

    # 根据遍历顺序排序（基于图谱深度，而非创建时间）
    def calculate_node_depth(node_id: str, nodes_dict: dict, memo: dict = None) -> int:
        """计算节点在图谱中的深度（topic_root=0）"""
        if memo is None:
            memo = {}
        if node_id in memo:
            return memo[node_id]
        
        node = nodes_dict.get(node_id)
        if not node:
            return 0
        
        parent_ids = node.get("parent_ids", [])
        if not parent_ids:
            # 没有父节点，深度为0（topic_root）
            memo[node_id] = 0
            return 0
        
        # 深度 = 父节点的最大深度 + 1
        max_parent_depth = max(
            calculate_node_depth(pid, nodes_dict, memo)
            for pid in parent_ids
        )
        depth = max_parent_depth + 1
        memo[node_id] = depth
        return depth
    
    # 构建节点ID到节点数据的映射
    nodes_dict = {n["id"]: n for n in graph_data["nodes"]}
    depth_memo = {}
    
    # 计算每个论点的深度
    for topic in all_topics + completed_topics:
        topic["depth"] = calculate_node_depth(topic["id"], nodes_dict, depth_memo)
    
    # 根据遍历顺序排序
    # bottom_up(从下往上)=叶子节点先=深度降序，top_down(从上往下)=父节点先=深度升序
    reverse_order = req.eval_traversal_order == "bottom_up"  # bottom_up=True → reverse=True(深度降序)
    all_topics.sort(key=lambda t: (t.get("depth", 0), t.get("created_at", "")), reverse=reverse_order)
    completed_topics.sort(key=lambda t: (t.get("depth", 0), t.get("created_at", "")), reverse=reverse_order)
    sorted_topics = all_topics  # 只包含未完成的论点

    if completed_topics:
        logger.info(f"[convergence] 已跳过 {len(completed_topics)} 个已完成论点，待评估 {len(sorted_topics)} 个")
    logger.info(f"[convergence] 遍历顺序: {req.eval_traversal_order} ({'从下往上(叶→父)' if reverse_order else '从上往下(父→叶)'})")

    # 如果未提供 topic，从图谱的 topic 类型节点中提取
    topic = req.topic
    if not topic:
        topic_nodes = [n for n in graph_data["nodes"] if n.get("type") == "topic"]
        if topic_nodes:
            topic = topic_nodes[0].get("label", "未命名主题")
        else:
            topic = "未命名主题"

    session_id = str(uuid.uuid4())

    from models.session import EvalDimension
    
    # 转换 eval_dimensions 为 EvalDimension 对象列表
    eval_dims = None
    if req.eval_dimensions:
        eval_dims = [
            EvalDimension(**d) if isinstance(d, dict) else d
            for d in req.eval_dimensions
        ]
    
    # 如果未指定评价维度，从持久化配置加载默认值
    if not eval_dims:
        from services.dimension_service import load_default_dimensions
        eval_dims = load_default_dimensions()
    
    # 构建 session config
    session_config = SessionConfig(
        topic=topic,
        topic_description="",  # 标准轮不使用 topic_description
        conv_guidance=req.conv_guidance,  # 传递标准轮指导语
        debug_mode=req.debug_mode,
        enable_diverge_mode=False,
        eval_strategy=req.eval_strategy,
        eval_traversal_order=req.eval_traversal_order,
        max_eval_rounds_per_node=req.max_eval_rounds_per_node,
        eval_feasibility_threshold=req.eval_feasibility_threshold,
        eval_dimensions=eval_dims,  # 使用转换后的维度列表
    )

    _session_state["session_id"] = session_id
    _session_state["config"] = session_config.model_dump()
    _session_state["current_round"] = 0
    _session_state["current_mode"] = "standard"
    _session_state["phase"] = "convergence"
    _session_state["sorted_topics"] = sorted_topics
    _session_state["current_macro_index"] = 0
    _session_state["current_micro_round"] = 0
    _session_state["final_verdicts"] = []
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
        except Exception as e:
            logger.error(f"task EXCEPTION: {e}")
    task.add_done_callback(_task_done_cb)
    _session_state["task"] = task
    return {"session_id": session_id, "status": "started", "topic_count": len(sorted_topics), "topic": topic}


async def _run_brainstorm_convergence(session_id: str, config: SessionConfig, graph_data: dict, sorted_topics: list, agent_ids_conv: list = None, completed_topics: list = None, eval_traversal_order: str = "bottom_up"):
    """
    后台运行 LangGraph 状态机，直接进入 convergence phase。
    跳过 divergence，从 phase_router -> convergence 开始。
    """
    from config import app_config
    from engine.graph import create_brainstorm_graph
    from engine.state import make_initial_state
    from loaders.config_loader import (
        get_agent_dir,
        load_all_agents,
        load_skills_manifest,
    )
    from models.agent import AgentState
    from services.conclusion_merger import ConclusionMerger
    from services.knowledge_graph import KnowledgeGraphService
    from services.llm_service import DashScopeLLMService
    from services.log_service import LogService
    from services.persist_service import PersistService
    from ws.hub import manager as ws_hub

    logger.info(f"[convergence] Task started for session {session_id}")

    app_config.ensure_dirs()

    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
    log = LogService(app_config.ACTION_LOG_PATH, app_config.REJECTED_LOG_PATH, app_config.TOOL_CALLS_LOG_PATH)
    llm = DashScopeLLMService(
        api_key=app_config.DASHSCOPE_API_KEY,
        model=app_config.DASHSCOPE_MODEL,
        timeout=app_config.LLM_TIMEOUT,
        log_path=app_config.LLM_LOG_PATH,
        ws_hub=ws_hub,
    )
    merger = ConclusionMerger(embedding_model=app_config.DASHSCOPE_EMBEDDING_MODEL)
    kg = KnowledgeGraphService(persist)

    # 用已有的 graph_data 初始化知识图谱
    # 保存遍历顺序到图谱
    if "traversal_order" not in graph_data:
        graph_data["traversal_order"] = eval_traversal_order
        logger.info(f"[convergence] 保存遍历顺序到图谱: {eval_traversal_order}")
    
    await kg.initialize_from_data(graph_data)

    # ── 加载标准轮 Agent ──
    metas_conv = load_all_agents(app_config.AGENTS_CONV_DIR)
    logger.info(f"[convergence] loaded {len(metas_conv)} agents")

    def prepare_agent(meta, agents_dir):
        agent_dir = get_agent_dir(agents_dir, meta.id)
        if not agent_dir:
            return AgentState.from_meta(meta).model_dump()
        manifest = load_skills_manifest(agent_dir)
        state = AgentState.from_meta(
            meta, agent_dir=agent_dir, skills_manifest=manifest, skills_text=""
        )
        return state.model_dump()

    # 根据前端勾选过滤 Agent（如果列表为空则使用目录下所有 Agent）
    agent_ids_conv_set = set(agent_ids_conv) if agent_ids_conv else None

    agents_conv_data = []
    for m in metas_conv:
        if agent_ids_conv_set is None or m.id in agent_ids_conv_set:
            agents_conv_data.append(prepare_agent(m, app_config.AGENTS_CONV_DIR))
    logger.info(f"[convergence] agents_conv_data prepared: {len(agents_conv_data)} agents")

    await ws_hub.broadcast({
        "type": "skills_ready",
        "data": {
            "message": f"已从知识图谱加载 {len(sorted_topics)} 个论点，直接进入标准轮" + 
                      (f"（已跳过 {len(completed_topics)} 个已完成论点）" if completed_topics else ""),
            "agents_div": [],
            "agents_conv": [{"id": a["id"], "name": a["name"]} for a in agents_conv_data],
            "skipped_topics": len(completed_topics) if completed_topics else 0,  # 新增：跳过的论点数量
        },
    })

    graph = create_brainstorm_graph(llm, ws_hub, kg, log, persist, merger)

    # 构造初始状态：phase 直接设为 convergence，sorted_topics 已填充
    initial_state = make_initial_state(session_id, config.topic, [], agents_conv_data, config.model_dump())
    initial_state["phase"] = "convergence"
    initial_state["sorted_topics"] = sorted_topics
    initial_state["knowledge_graph"] = graph_data

    # 清理上一会话遗留的调试步进事件
    clear_step_event(session_id)

    _session_state["status"] = "running"
    _session_state["current_round"] = 0
    _session_state["phase"] = "convergence"
    _session_state["sorted_topics"] = sorted_topics
    _session_state["current_macro_index"] = 0
    _session_state["current_micro_round"] = 0
    _session_state["final_verdicts"] = []

    try:
        logger.info(f"[convergence] calling ainvoke")
        final_state = await graph.ainvoke(initial_state)
        logger.info(f"[convergence] ainvoke returned, phase={final_state.get('phase')}")
        # 保存最终状态到全局缓存，供快照保存使用
        update_graph_state(session_id, dict(final_state))
        _session_state["status"] = "done"
        _session_state["current_round"] = final_state.get("round", 0)
        _session_state["phase"] = final_state.get("phase", "done")
        _session_state["sorted_topics"] = final_state.get("sorted_topics", [])
        _session_state["current_macro_index"] = final_state.get("current_macro_index", 0)
        _session_state["current_micro_round"] = final_state.get("current_micro_round", 0)
        _session_state["final_verdicts"] = final_state.get("final_verdicts", [])
        # 会话完成后清理同步事件（保留 graph_state 供快照使用）
        confirm_events.pop(session_id, None)
        step_events.pop(session_id, None)
        confirmed_topics_store.pop(session_id, None)
        session_states.pop(session_id, None)
    except asyncio.CancelledError:
        _session_state["status"] = "idle"
        cleanup_session_global_state(session_id)
    except Exception as e:
        _session_state["status"] = "idle"
        cleanup_session_global_state(session_id)
        await ws_hub.broadcast({"type": "error", "data": {"message": str(e)}})
        raise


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

    session_id = str(uuid.uuid4())
    _session_state["session_id"] = session_id
    _session_state["config"] = config.model_dump()
    _session_state["current_round"] = 0
    _session_state["current_mode"] = "diverge" if config.enable_diverge_mode else "standard"
    _pause_event.set()

    task = asyncio.create_task(_run_brainstorm(session_id, config))
    _session_state["task"] = task
    return {"session_id": session_id, "status": "started"}


@router.post("/reset")
async def reset_session():
    """重置会话状态"""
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
    _session_state["sorted_topics"] = []
    _session_state["final_verdicts"] = []
    _pause_event.set()
    return {"status": "reset"}


# ── 统一控制端点 ──────────────────────────────────────────────────────────

_PHASE_ORDER = ["divergence", "convergence", "done"]


class ConfirmTopicsRequest(BaseModel):
    session_id: str
    topics: list  # 用户编辑后的论点列表，每项至少包含 id 和 label
    conv_guidance: str = ""  # 标准轮指导语（可选）
    eval_dimensions: list = []  # 评分维度配置（可选）


class StepRequest(BaseModel):
    session_id: str
    auto_mode: bool | None = None


class ControlRequest(BaseModel):
    action: str
    target_phase: Optional[str] = None


@router.post("/control")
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


@router.post("/confirm-topics")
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


@router.post("/step")
async def step_session(req: StepRequest):
    # 调试模式下用户点击”下一步”，触发引擎继续执行下一个节点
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

    event = get_step_event(session_id)
    event.set()
    return {"status": "stepped"}


# ──────────────────────────── 快照 API ────────────────────────────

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
        queue = graph_state.get("eval_node_queue", [])
        idx = graph_state.get("eval_current_node_index", 0)
        current_round = graph_state.get("eval_current_round", 0)

        if idx >= len(queue):
            return "convergence_done"  # 所有论点评估完成
        if not queue:
            return "waiting_for_convergence_setup"  # 等待标准轮初始化
        return "continue_convergence"  # 继续进行标准轮评估

    elif phase == "done":
        return "session_done"
    elif phase == "verdict":
        return "verdict_in_progress"  # backward compat: old snapshots may have verdict phase

    return "unknown"


class SnapshotSaveRequest(BaseModel):
    """保存快照请求"""
    session_id: str
    snapshot_name: str = ""  # 可选，默认为时间戳


class SnapshotLoadRequest(BaseModel):
    """加载快照请求"""
    session_id: str
    snapshot_name: str


@router.post("/snapshot/save")
async def save_snapshot(req: SnapshotSaveRequest):
    """保存当前会话的完整快照（调试模式）"""
    from config import app_config
    from services.log_service import LogService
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
    log_service = LogService(
        app_config.ACTION_LOG_PATH,
        app_config.REJECTED_LOG_PATH,
        app_config.TOOL_CALLS_LOG_PATH,
    )
    snapshot_service = SnapshotService()

    try:
        # 1. 读取知识图谱
        graph = await persist.load_graph()
        graph_data = graph.model_dump() if graph else {}

        # 2. 读取 LLM 调用历史
        llm_calls = await log_service.read_llm_calls()

        # 3. 读取行动日志
        action_log = await log_service.read_action_log()

        # 4. 获取当前 BrainStormState
        # 优先使用 latest_graph_state（LangGraph 运行时的完整状态）
        # 如果为空则回退到从 _session_state 重构
        graph_st = get_graph_state(req.session_id)
        if graph_st:
            brain_storm_state = dict(graph_st)
        else:
            # 回退：从 _session_state 重构（包含所有已知字段）
            config_data = _session_state.get("config", {})
            brain_storm_state = {
                "session_id": req.session_id,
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
                "host_decisions": [],
                "verdict_votes": [],
                "final_verdicts": _session_state.get("final_verdicts", []),
                "div_round": 0,
                "no_new_ideas_streak": 0,
                "core_topic_summary": "",
                "diverge_speech_history": [],
                "waiting_for_confirmation": False,
                "confirmed_topics": [],
                "eval_node_queue": [],
                "eval_current_node_index": 0,
                "eval_current_round": 0,
                "eval_speeches": [],
                "eval_voted_agent_ids": [],
                "eval_discussed_nodes": [],
                "eval_dedup_host_result": {},
                "eval_dedup_votes": [],
                "eval_dedup_voted_agent_ids": [],
                "eval_scores": [],
                "eval_agent_abstractions": [],
                "eval_threshold_result": {},
                "_dedup_skip": False,
            }

        # 5. 推断下一步动作
        next_action = _determine_next_action(brain_storm_state, _session_state)

        # 6. 保存快照（将 next_action 传入 meta）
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
    except Exception as e:
        logger.error(f"Failed to save snapshot: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"保存快照失败: {str(e)}")


@router.post("/snapshot/load")
async def load_snapshot(req: SnapshotLoadRequest):
    """加载快照并恢复会话（调试模式）"""
    from config import app_config
    from services.persist_service import PersistService

    # 检查当前会话状态
    if _session_state.get("status") in ("running", "paused"):
        raise HTTPException(status_code=400, detail="请先停止当前会话（/quit）再加载快照")

    snapshot_service = SnapshotService()

    try:
        # 1. 加载快照
        snapshot = await snapshot_service.load_snapshot(
            session_id=req.session_id,
            snapshot_name=req.snapshot_name,
        )

        if not snapshot:
            raise HTTPException(status_code=404, detail="快照不存在")

        state = snapshot["state"]
        graph_data = snapshot["graph"]
        llm_calls = snapshot["llm_calls"]
        action_log = snapshot["action_log"]
        meta = snapshot["meta"]

        next_action = meta.get("next_action", "")
        state_summary = meta.get("state_summary", {})

        logger.info(f"Snapshot loaded: {req.snapshot_name}")
        logger.info(
            f"  Phase: {state.get('phase')}, div_round: {state_summary.get('div_round', 0)}, "
            f"macro_index: {state_summary.get('current_macro_index', 0)}, "
            f"micro_round: {state_summary.get('current_micro_round', 0)}"
        )
        logger.info(f"  LLM calls: {len(llm_calls)}, Actions: {len(action_log)}")
        logger.info(f"  next_action: {next_action}")

        # 2. 恢复知识图谱
        persist = PersistService(
            graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
            agents_state_path=app_config.AGENTS_STATE_PATH,
            session_meta_path=app_config.SESSION_META_PATH,
        )
        from models.graph_models import KnowledgeGraph
        graph = KnowledgeGraph(**graph_data)
        await persist.save_graph(graph)

        # 3. 恢复完整的 BrainStormState 到 latest_graph_state
        # 这样后续 save_snapshot 可以获取到完整状态
        update_graph_state(req.session_id, state)

        # 4. 更新 _session_state（所有字段，不只是部分）
        config_data = state.get("config", {})
        _session_state["session_id"] = req.session_id
        _session_state["status"] = "paused"  # 加载后暂停，等待用户确认
        _session_state["current_round"] = state.get("round", 0)
        _session_state["current_mode"] = state.get("mode", "diverge")
        _session_state["phase"] = state.get("phase", "divergence")
        _session_state["config"] = config_data
        _session_state["sorted_topics"] = state.get("sorted_topics", [])
        _session_state["current_macro_index"] = state.get("current_macro_index", 0)
        _session_state["current_micro_round"] = state.get("current_micro_round", 0)
        _session_state["final_verdicts"] = state.get("final_verdicts", [])

        # 5. 根据 next_action 生成用户友好的提示
        next_action_descriptions = {
            "continue_divergence": "继续进行发散轮，点击「下一步」开始新一轮发散",
            "divergence_ending": "发散轮即将结束，即将进入论点审查环节",
            "waiting_for_topic_confirmation": "请审查并确认/编辑发散轮生成的论点列表",
            "continue_convergence": "继续进行标准轮评估，点击「下一步」继续评估当前论点",
            "convergence_done": "所有论点评估完成，会话即将结束",
            "waiting_for_convergence_setup": "请先启动标准轮（从知识图谱加载论点）",
            "session_done": "会话已完成",
            "verdict_in_progress": "裁决阶段进行中",
            "unknown": "状态不明确，请重新启动会话",
        }
        next_action_hint = next_action_descriptions.get(next_action, "未知状态")

        return {
            "status": "ok",
            "message": f"快照已加载: {req.snapshot_name}",
            "snapshot_meta": meta,
            "next_action": next_action,
            "next_action_hint": next_action_hint,
            "session_state": {
                "session_id": req.session_id,
                "phase": state.get("phase"),
                "div_round": state_summary.get("div_round", 0),
                "round": state.get("round", 0),
                "topic": config_data.get("topic", state.get("topic", "")),
                "current_macro_index": state_summary.get("current_macro_index", 0),
                "current_micro_round": state_summary.get("current_micro_round", 0),
                "eval_current_node_index": state_summary.get("eval_current_node_index", 0),
                "eval_node_queue_length": state_summary.get("eval_node_queue_length", 0),
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to load snapshot: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"加载快照失败: {str(e)}")


class SnapshotResumeRequest(BaseModel):
    """从快照恢复（重启图执行）请求"""
    session_id: str
    snapshot_name: str


@router.post("/snapshot/resume")
async def resume_from_snapshot(req: SnapshotResumeRequest, background_tasks: BackgroundTasks):
    """
    从已加载的快照重启图执行。
    流程：先调用 load_snapshot 加载状态，然后以该状态为初始状态启动 graph.ainvoke。
    """
    from config import app_config
    from engine.graph import create_brainstorm_graph
    from engine.state import make_initial_state
    from loaders.config_loader import get_agent_dir, load_all_agents, load_skills_manifest
    from models.agent import AgentState
    from models.session import SessionConfig
    from services.conclusion_merger import ConclusionMerger
    from services.knowledge_graph import KnowledgeGraphService
    from services.llm_service import DashScopeLLMService
    from services.log_service import LogService
    from services.persist_service import PersistService
    from ws.hub import manager as ws_hub

    if _session_state.get("status") == "running":
        raise HTTPException(status_code=400, detail="请先停止当前会话（/quit）再恢复快照")

    # 1. 加载快照
    snapshot_service = SnapshotService()
    snapshot = await snapshot_service.load_snapshot(
        session_id=req.session_id,
        snapshot_name=req.snapshot_name,
    )
    if not snapshot:
        raise HTTPException(status_code=404, detail="快照不存在")

    state = snapshot["state"]
    graph_data = snapshot["graph"]

    # 2. 从保存的状态中提取配置和参数
    config_data = state.get("config", {})
    topic = state.get("topic", config_data.get("topic", "未命名主题"))
    phase = state.get("phase", "divergence")
    mode = state.get("mode", "diverge")

    # 3. 重新加载 Agent
    agents_div_data = state.get("agents_div", [])
    agents_conv_data = state.get("agents_conv", [])

    # 如果保存时 agents 为空，尝试从目录重新加载
    if not agents_div_data:
        metas_div = load_all_agents(app_config.AGENTS_DIV_DIR)
        agents_div_data = [
            AgentState.from_meta(m).model_dump()
            for m in metas_div
        ]
    if not agents_conv_data:
        metas_conv = load_all_agents(app_config.AGENTS_CONV_DIR)
        agents_conv_data = [
            AgentState.from_meta(m).model_dump()
            for m in metas_conv
        ]

    # 4. 构建 SessionConfig
    session_config = SessionConfig(
        topic=topic,
        topic_description=config_data.get("topic_description", ""),
        debug_mode=config_data.get("debug_mode", True),
        enable_diverge_mode=mode == "diverge",
        eval_strategy=config_data.get("eval_strategy", "top_down"),
        max_eval_rounds_per_node=config_data.get("max_eval_rounds_per_node", 5),
        eval_feasibility_threshold=config_data.get("eval_feasibility_threshold", 0.5),
        conv_guidance=config_data.get("conv_guidance", ""),
    )

    # 5. 初始化服务
    app_config.ensure_dirs()
    persist = PersistService(
        graph_path=app_config.KNOWLEDGE_GRAPH_PATH,
        agents_state_path=app_config.AGENTS_STATE_PATH,
        session_meta_path=app_config.SESSION_META_PATH,
    )
    log = LogService(app_config.ACTION_LOG_PATH, app_config.REJECTED_LOG_PATH, app_config.TOOL_CALLS_LOG_PATH)
    llm = DashScopeLLMService(
        api_key=app_config.DASHSCOPE_API_KEY,
        model=app_config.DASHSCOPE_MODEL,
        timeout=app_config.LLM_TIMEOUT,
        log_path=app_config.LLM_LOG_PATH,
        ws_hub=ws_hub,
    )
    merger = ConclusionMerger(embedding_model=app_config.DASHSCOPE_EMBEDDING_MODEL)
    kg = KnowledgeGraphService(persist)
    await kg.initialize_from_data(graph_data)

    # 6. 创建图
    graph = create_brainstorm_graph(llm, ws_hub, kg, log, persist, merger)

    # 7. 构建初始状态：使用保存的状态，但确保 phase 正确
    initial_state = make_initial_state(req.session_id, topic, agents_div_data, agents_conv_data, session_config.model_dump())
    # 用保存的状态覆盖所有字段
    for key, value in state.items():
        if key in initial_state:
            initial_state[key] = value
    initial_state["session_id"] = req.session_id

    # 8. 清理旧的调试事件
    clear_step_event(req.session_id)

    # 如果快照保存时正在等待用户确认论点，预创建 confirm_event
    # 这样 /confirm-topics API 可以正常工作
    if state.get("waiting_for_confirmation", False):
        event = get_confirm_event(req.session_id)
        # 不 set()，保持未设置状态，等待用户通过 /confirm 触发
        logger.info(
            f"[resume_from_snapshot] waiting_for_confirmation=True, "
            f"pre-created confirm_event for {req.session_id[:8]}"
        )

    # 9. 更新 session state
    _session_state["session_id"] = req.session_id
    _session_state["status"] = "running"
    _session_state["current_round"] = state.get("round", 0)
    _session_state["current_mode"] = mode
    _session_state["phase"] = phase
    _session_state["config"] = config_data
    _session_state["sorted_topics"] = state.get("sorted_topics", [])
    _session_state["current_macro_index"] = state.get("current_macro_index", 0)
    _session_state["current_micro_round"] = state.get("current_micro_round", 0)
    _session_state["final_verdicts"] = state.get("final_verdicts", [])

    # 10. 后台启动图执行
    async def _run_from_snapshot():
        try:
            final_state = await graph.ainvoke(initial_state)
            update_graph_state(req.session_id, dict(final_state))
            _session_state["status"] = "done"
            _session_state["current_round"] = final_state.get("round", 0)
            _session_state["phase"] = final_state.get("phase", "done")
            _session_state["sorted_topics"] = final_state.get("sorted_topics", [])
            _session_state["current_macro_index"] = final_state.get("current_macro_index", 0)
            _session_state["current_micro_round"] = final_state.get("current_micro_round", 0)
            _session_state["final_verdicts"] = final_state.get("final_verdicts", [])
            # 会话完成后清理同步事件（保留 graph_state 供快照使用）
            confirm_events.pop(req.session_id, None)
            step_events.pop(req.session_id, None)
            confirmed_topics_store.pop(req.session_id, None)
            session_states.pop(req.session_id, None)
        except asyncio.CancelledError:
            _session_state["status"] = "idle"
            cleanup_session_global_state(req.session_id)
        except Exception as e:
            _session_state["status"] = "idle"
            cleanup_session_global_state(req.session_id)
            await ws_hub.broadcast({"type": "error", "data": {"message": str(e)}})
            raise

    task = asyncio.create_task(_run_from_snapshot())
    _session_state["task"] = task

    def _task_done_cb(t):
        try:
            t.result()
        except Exception as e:
            logger.error(f"resume_from_snapshot task EXCEPTION: {e}")
    task.add_done_callback(_task_done_cb)

    logger.info(f"Resumed from snapshot: {req.session_id[:8]}.../{req.snapshot_name}, phase={phase}")
    return {
        "status": "ok",
        "message": f"已从快照 {req.snapshot_name} 恢复执行",
        "session_id": req.session_id,
        "phase": phase,
    }


@router.get("/snapshot/list")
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
    except Exception as e:
        logger.error(f"Failed to list snapshots: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"列出快照失败: {str(e)}")


@router.delete("/snapshot/delete")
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
    except Exception as e:
        logger.error(f"Failed to delete snapshot: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"删除快照失败: {str(e)}")
