"""交互式头脑风暴 Tools: 启动、轮询、确认、停止"""
import asyncio
import json
import logging

from mcp_server.config import (
    DEFAULT_MAX_DIV_ROUNDS,
    DEFAULT_MAX_RAW_IDEAS,
    HARD_LIMIT_MAX_DIV_ROUNDS,
    HARD_LIMIT_MAX_RAW_IDEAS,
    override_data_dir,
)
from mcp_server.session_manager import (
    acquire_session,
    cleanup_last_node_count,
    clear_preparation_state,
    get_background_task,
    get_captured_state,
    get_current_session_id,
    get_mcp_settings,
    get_preparation_state,
    release_session,
    set_background_task,
)
from mcp_server.tools.brainstorm_helpers import (
    build_error_result,
    build_summary_result,
    collect_progress_data,
    format_running_progress,
)

logger = logging.getLogger(__name__)


def _build_session_hooks(session_id: str, captured_state: dict):
    """构建 SessionHooks"""
    from routers.session.state import confirm_events, get_confirm_event

    confirm_event = get_confirm_event(session_id)

    def _capture_update_graph_state(sid: str, state: dict):
        from routers.session.state import latest_graph_state
        latest_graph_state[sid] = state
        captured_state.update(state)

    from services.brainstorm_runner import SessionHooks

    hooks = SessionHooks(
        clear_step_event=_clear_step_event,
        update_graph_state=_capture_update_graph_state,
        cleanup_session_global_state=_cleanup_session_global_state,
        get_confirm_event=_get_confirm_event,
        confirm_events=confirm_events,
        step_events={},
        confirmed_topics_store=_get_confirmed_topics_store(),
        session_states={},
    )
    return hooks, confirm_event


async def _auto_confirm_monitor(session_id: str, captured_state: dict):
    """后台监控：检测到 waiting_for_confirmation 时自动确认主题，跳过用户交互。"""
    from routers.session.state import (
        confirm_events,
        confirmed_topics_store,
        latest_graph_state,
    )

    while True:
        await asyncio.sleep(0.5)

        task = get_background_task()
        if task and task.done():
            return

        graph_state = latest_graph_state.get(session_id)
        if not graph_state:
            continue

        if graph_state.get("waiting_for_confirmation"):
            sorted_topics = graph_state.get("sorted_topics", [])
            confirmed_topics_store[session_id] = {
                "topics": sorted_topics,
                "conv_guidance": "",
            }
            event = confirm_events.get(session_id)
            if event:
                event.set()
            logger.info(
                f"[mcp] auto_confirm: 自动确认 {len(sorted_topics)} 个主题 (session={session_id[:8]})"
            )
            return


def _validate_start_params(
    description: str,
    warm_start_anchors: str,
    max_div_rounds: int,
    max_raw_ideas: int,
    eval_dimensions: str,
) -> tuple[str, str, int, int, list | None, str | None]:
    """验证并解析 start_brainstorm 参数，返回解析后的值或错误 JSON。"""
    prep = get_preparation_state()
    settings = get_mcp_settings()

    if not description:
        description = prep.get("description", "")
    if not warm_start_anchors:
        warm_start_anchors = prep.get("warm_start_anchors", "")

    if max_div_rounds <= 0:
        max_div_rounds = settings["max_div_rounds"]
    if max_raw_ideas <= 0:
        max_raw_ideas = settings["max_raw_ideas"]

    max_div_rounds = min(max(1, max_div_rounds), HARD_LIMIT_MAX_DIV_ROUNDS)
    max_raw_ideas = min(max(1, max_raw_ideas), HARD_LIMIT_MAX_RAW_IDEAS)

    parsed_eval_dims = None
    if eval_dimensions:
        try:
            parsed_eval_dims = json.loads(eval_dimensions)
        except json.JSONDecodeError:
            return None, json.dumps({
                "error": "invalid_eval_dimensions",
                "message": "eval_dimensions 不是合法的 JSON 字符串",
            }, ensure_ascii=False)
    elif prep.get("eval_dimensions"):
        parsed_eval_dims = prep["eval_dimensions"]

    return (description, warm_start_anchors, max_div_rounds,
            max_raw_ideas, parsed_eval_dims, None)


def _build_session_config(
    topic: str,
    description: str,
    max_div_rounds: int,
    max_raw_ideas: int,
    agent_ids_div: str,
    agent_ids_conv: str,
    warm_start_anchors: str,
    parsed_eval_dims: list | None,
) -> "SessionConfig":
    """构建 SessionConfig 实例。"""
    from models.session import SessionConfig

    settings = get_mcp_settings()
    div_ids = [x.strip() for x in agent_ids_div.split(",") if x.strip()] if agent_ids_div else []
    conv_ids = [x.strip() for x in agent_ids_conv.split(",") if x.strip()] if agent_ids_conv else []

    return SessionConfig(
        topic=topic,
        topic_description=description,
        max_div_rounds=max_div_rounds,
        max_raw_ideas=max_raw_ideas,
        debug_mode=False,
        agent_ids_div=div_ids,
        agent_ids_conv=conv_ids,
        warm_start_anchors=warm_start_anchors,
        eval_dimensions=parsed_eval_dims or [],
        working_memory_window=settings["working_memory_window"],
        conclusion_similarity_threshold=settings["conclusion_similarity_threshold"],
        diverge_max_original=settings["diverge_max_original"],
        diverge_max_derivative=settings["diverge_max_derivative"],
        deep_cultivate_max_derivative=settings["deep_cultivate_max_derivative"],
        deep_cultivate_max_original=settings["deep_cultivate_max_original"],
    )


def _build_session_state(session_id: str, config: "SessionConfig") -> dict:
    """构建初始 session 状态字典。"""
    return {
        "status": "idle",
        "session_id": session_id,
        "config": config.model_dump(),
        "current_round": 0,
        "current_mode": "diverge",
        "task": None,
        "phase": "divergence",
        "sorted_topics": [],
        "current_macro_index": 0,
        "current_micro_round": 0,
    }


async def _launch_brainstorm_task(
    session_id: str,
    config: "SessionConfig",
    session_state: dict,
    captured_state: dict,
    hooks,
):
    """创建并启动后台 brainstorm 任务。"""
    from services.brainstorm_runner import BrainstormRunner

    async def _run():
        monitor_task = asyncio.create_task(
            _auto_confirm_monitor(session_id, captured_state)
        )
        try:
            await BrainstormRunner.run_diverge(
                session_id=session_id,
                config=config,
                session_state=session_state,
                hooks=hooks,
            )
        except asyncio.CancelledError:
            logger.info(f"[mcp] brainstorm cancelled: {session_id[:8]}")
        except Exception as e:
            logger.error(f"[mcp] brainstorm failed: {e}", exc_info=True)
            captured_state["_error"] = str(e)
        finally:
            monitor_task.cancel()
            cleanup_last_node_count(session_id)
            clear_preparation_state()

    task = asyncio.create_task(_run())
    set_background_task(task)


async def start_brainstorm(
    topic: str,
    description: str = "",
    max_div_rounds: int = 0,
    max_raw_ideas: int = 0,
    warm_start_anchors: str = "",
    eval_dimensions: str = "",
    agent_ids_div: str = "",
    agent_ids_conv: str = "",
) -> str:
    """启动头脑风暴（后台异步运行，立即返回 session_id）。

    如果之前已通过 prepare_topic/prepare_eval_dimensions/prepare_agents/prepare_warm_start
    完成了准备步骤，那些结果会自动被读取使用（参数为默认值时从缓存读取）。

    启动后可调用 get_session_progress(session_id) 查看进度。
    完成后调用 get_brainstorm_details 获取完整结果。

    Args:
        topic: 头脑风暴主题（必填）
        description: 主题补充描述（留空时从准备缓存读取）
        max_div_rounds: 最大发散轮数 (1-5)，0 表示使用 get_settings 中的配置
        max_raw_ideas: 最大原始想法数 (1-100)，0 表示使用 get_settings 中的配置
        warm_start_anchors: 热启动思维锚点文本（留空时从准备缓存读取）
        eval_dimensions: 评价维度 JSON 数组字符串（留空时从准备缓存读取）
        agent_ids_div: 发散轮 Agent ID 列表，逗号分隔（可选，留空使用全部）
        agent_ids_conv: 标准轮 Agent ID 列表，逗号分隔（可选，留空使用全部）
    """
    session_id = await acquire_session()
    if not session_id:
        return json.dumps({
            "error": "session_busy",
            "message": "当前已有头脑风暴在运行，请等待完成后再试。",
        }, ensure_ascii=False)

    override_data_dir()

    result = _validate_start_params(
        description, warm_start_anchors, max_div_rounds, max_raw_ideas, eval_dimensions,
    )
    if len(result) == 2:
        release_session()
        return result[1]

    description, warm_start_anchors, max_div_rounds, max_raw_ideas, parsed_eval_dims, _ = result

    config = _build_session_config(
        topic, description, max_div_rounds, max_raw_ideas,
        agent_ids_div, agent_ids_conv, warm_start_anchors, parsed_eval_dims,
    )
    session_state = _build_session_state(session_id, config)

    captured_state = get_captured_state()
    hooks, _ = _build_session_hooks(session_id, captured_state)

    await _launch_brainstorm_task(session_id, config, session_state, captured_state, hooks)

    return json.dumps({
        "session_id": session_id,
        "status": "started",
        "topic": topic,
        "max_div_rounds": max_div_rounds,
        "max_raw_ideas": max_raw_ideas,
        "message": "头脑风暴已在后台启动。需要时可调用 get_session_progress 查看当前进度。",
    }, ensure_ascii=False, indent=2)


async def get_session_progress(session_id: str) -> str:
    """查询头脑风暴当前进度。

    返回中文友好的进度描述，包括当前阶段、进度和产出数量。
    仅在用户主动询问时调用。完成后请调用 get_brainstorm_details 获取完整结果。

    Args:
        session_id: start_brainstorm 返回的 session_id
    """
    if session_id != get_current_session_id():
        return json.dumps({
            "error": "invalid_session",
            "message": "session_id 不匹配当前运行中的 session",
        }, ensure_ascii=False)

    task = get_background_task()
    if task is None:
        return json.dumps({
            "error": "no_session",
            "message": "当前没有运行中的头脑风暴",
        }, ensure_ascii=False)

    data = collect_progress_data(session_id)
    graph_state = data["graph_state"]

    if data["task_done"]:
        if data["has_error"]:
            return json.dumps(build_error_result(
                session_id, data["captured"]["_error"], graph_state
            ), ensure_ascii=False, indent=2)

        if graph_state:
            summary = build_summary_result(graph_state, session_id)
            return json.dumps(summary, ensure_ascii=False, indent=2)

        return json.dumps({
            "session_id": session_id,
            "status": "completed",
            "message": "头脑风暴已完成。请调用 get_brainstorm_details 获取完整结果，然后调用 stop_session 清理资源。",
        }, ensure_ascii=False, indent=2)

    if graph_state is None:
        return json.dumps({
            "session_id": session_id,
            "status": "initializing",
            "progress_message": "正在初始化头脑风暴，加载 Agent 和配置...",
        }, ensure_ascii=False, indent=2)

    result = format_running_progress(session_id, graph_state)
    return json.dumps(result, ensure_ascii=False, indent=2)


async def stop_session(session_id: str) -> str:
    """停止当前头脑风暴并清理所有资源。

    头脑风暴结束后（无论正常完成还是出错）必须调用此 tool 释放 session 锁，
    否则无法启动新的头脑风暴。

    Args:
        session_id: start_brainstorm 返回的 session_id
    """
    from routers.session.state import cleanup_session_global_state

    if session_id != get_current_session_id():
        return json.dumps({
            "error": "invalid_session",
            "message": "session_id 不匹配当前 session",
        }, ensure_ascii=False)

    task = get_background_task()
    if task and not task.done():
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=5.0)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass

    cleanup_session_global_state(session_id)
    cleanup_last_node_count(session_id)
    release_session()

    return json.dumps({
        "status": "stopped",
        "session_id": session_id,
        "message": "头脑风暴已停止，资源已清理。可以启动新的头脑风暴。",
    }, ensure_ascii=False, indent=2)


def _clear_step_event(session_id: str):
    pass


def _cleanup_session_global_state(session_id: str):
    from routers.session.state import cleanup_session_global_state
    cleanup_session_global_state(session_id)


def _get_confirm_event(session_id: str):
    from routers.session.state import confirm_events
    if session_id not in confirm_events:
        confirm_events[session_id] = asyncio.Event()
    return confirm_events[session_id]


def _get_confirmed_topics_store():
    from routers.session.state import confirmed_topics_store
    return confirmed_topics_store
