"""Brainstorm session lifecycle runner -- core execution logic extracted from session router."""
import asyncio
import logging
from dataclasses import dataclass
from typing import Callable

from fastapi import HTTPException

from models.agent import AgentState
from models.session import SessionConfig
from services.brainstorm_helpers import (
    agent_frontend_dict,
    build_session_config_from_snapshot,
    load_snapshot,
    overlay_state_on_initial,
    populate_session_agents,
    reload_agents_from_snapshot,
    restore_session_state,
)

logger = logging.getLogger(__name__)


@dataclass
class SessionHooks:
    """Callbacks and global-state references needed by BrainstormRunner.

    Passed in by the session router so that BrainstormRunner can update
    session state and clean up without importing the router module directly
    (which would create a circular dependency).
    """

    clear_step_event: Callable
    update_graph_state: Callable
    cleanup_session_global_state: Callable
    get_confirm_event: Callable
    confirm_events: dict
    step_events: dict
    confirmed_topics_store: dict
    session_states: dict


class BrainstormRunner:
    """Encapsulates brainstorm session lifecycle: setup, run, convergence, snapshot resume."""

    # ── shared helpers ────────────────────────────────────────────────

    @staticmethod
    def _init_services(enable_explicit_cache: bool = False):
        """Create the standard set of services used by all run modes."""
        from config import app_config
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
        log_svc = LogService(
            app_config.ACTION_LOG_PATH,
            app_config.REJECTED_LOG_PATH,
            app_config.TOOL_CALLS_LOG_PATH,
            llm_log_path=app_config.LLM_LOG_PATH,
        )
        # 记录会话开始时的日志文件行数，供快照保存时隔离本次会话的日志
        log_svc.record_session_start()
        llm = DashScopeLLMService(
            api_key=app_config.DASHSCOPE_API_KEY,
            model=app_config.DASHSCOPE_MODEL,
            timeout=app_config.LLM_TIMEOUT,
            log_path=app_config.LLM_LOG_PATH,
            ws_hub=ws_hub,
            enable_explicit_cache=enable_explicit_cache,
        )
        merger = ConclusionMerger(embedding_model=app_config.DASHSCOPE_EMBEDDING_MODEL)
        kg = KnowledgeGraphService(persist)

        return app_config, persist, log_svc, llm, merger, kg, ws_hub

    @staticmethod
    def _prepare_agent(meta, agents_dir):
        """Build a full agent-state dict from a meta descriptor."""
        import os
        from config import app_config
        from loaders.config_loader import (
            get_agent_dir,
            load_personal_content,
            load_skills_manifest,
        )

        agent_dir = get_agent_dir(agents_dir, meta.id)
        # Fallback: baseline 模式使用扁平目录结构（agent.json 直接在 agents_dir 根目录下）
        if not agent_dir and os.path.isfile(os.path.join(agents_dir, "agent.json")):
            agent_dir = agents_dir
        if not agent_dir:
            return AgentState.from_meta(meta).model_dump()

        # 根据目录推断 phase，仅加载对应文件
        is_conv = os.path.normpath(agents_dir) == os.path.normpath(app_config.AGENTS_CONV_DIR)
        if is_conv:
            personal_content = load_personal_content(agent_dir)
            state = AgentState.from_meta(
                meta,
                agent_dir=agent_dir,
                personal_content=personal_content,
            )
        else:
            manifest = load_skills_manifest(agent_dir)
            state = AgentState.from_meta(
                meta,
                agent_dir=agent_dir,
                skills_manifest=manifest,
                skills_text="",
            )
        return state.model_dump()

    # Backward-compatible delegate for external callers
    _agent_frontend_dict = staticmethod(agent_frontend_dict)

    @staticmethod
    def _apply_final_state(session_state: dict, final_state: dict):
        """Write graph's final state back into the session state dict."""
        session_state["status"] = "done"
        session_state["current_round"] = final_state.get("round", 0)
        session_state["phase"] = final_state.get("phase", "done")
        session_state["sorted_topics"] = final_state.get("sorted_topics", [])
        session_state["current_macro_index"] = final_state.get("current_macro_index", 0)
        session_state["current_micro_round"] = final_state.get("current_micro_round", 0)

    @staticmethod
    def _cleanup_after_run(session_id: str, hooks: SessionHooks):
        """Remove per-session synchronisation primitives after a run finishes."""
        hooks.confirm_events.pop(session_id, None)
        hooks.step_events.pop(session_id, None)
        hooks.confirmed_topics_store.pop(session_id, None)
        hooks.session_states.pop(session_id, None)

    @staticmethod
    def _load_filtered_agents(metas, agent_ids: list | None, agents_dir: str, baseline_mode: bool = False) -> list:
        """加载并过滤 Agent 列表。"""
        from loaders.config_loader import load_all_agents

        id_set = set(agent_ids) if agent_ids and not baseline_mode else None
        return [
            BrainstormRunner._prepare_agent(m, agents_dir)
            for m in metas
            if id_set is None or m.id in id_set
        ]

    @staticmethod
    async def _execute_graph(session_state: dict, graph, initial_state: dict, ws_hub, hooks: SessionHooks, session_id: str):
        """执行图并处理异常/清理。"""
        try:
            final_state = await graph.ainvoke(initial_state)
            hooks.update_graph_state(session_id, dict(final_state))
            BrainstormRunner._apply_final_state(session_state, final_state)
            BrainstormRunner._cleanup_after_run(session_id, hooks)
        except asyncio.CancelledError:
            session_state["status"] = "idle"
            hooks.cleanup_session_global_state(session_id)
        except (RuntimeError, KeyError, ValueError, ConnectionError, OSError) as e:
            session_state["status"] = "idle"
            hooks.cleanup_session_global_state(session_id)
            await ws_hub.broadcast({"type": "error", "data": {"message": str(e)}})
            raise
        except Exception as e:
            logger.error(f"_execute_graph unexpected error: {e}", exc_info=True)
            session_state["status"] = "idle"
            hooks.cleanup_session_global_state(session_id)
            await ws_hub.broadcast({"type": "error", "data": {"message": str(e)}})
            raise

    @staticmethod
    def _init_session_state(session_state: dict, session_id: str, phase: str, **kwargs):
        """初始化会话运行状态字段。"""
        session_state["status"] = "running"
        session_state["current_round"] = kwargs.get("current_round", 0)
        session_state["phase"] = phase
        session_state["sorted_topics"] = kwargs.get("sorted_topics", [])
        session_state["current_macro_index"] = 0
        session_state["current_micro_round"] = 0

    # ── public API ────────────────────────────────────────────────────

    @staticmethod
    def _load_diverge_agents(config, app_config):
        """加载发散轮 Agent 元数据，处理 Baseline 模式。返回 (metas_div, metas_conv)。"""
        from loaders.config_loader import load_all_agents

        metas_div = load_all_agents(app_config.AGENTS_DIV_DIR)
        metas_conv = load_all_agents(app_config.AGENTS_CONV_DIR)

        if config.baseline_mode:
            from loaders.config_loader import load_baseline_agent
            meta_div = load_baseline_agent(app_config.AGENTS_DIV_BASELINE_DIR)
            meta_conv = load_baseline_agent(app_config.AGENTS_CONV_BASELINE_DIR)
            if not meta_div or not meta_conv:
                raise HTTPException(
                    status_code=400,
                    detail="Baseline mode requires agent.json in agents_div_baseline/ and agents_conv_baseline/",
                )
            metas_div = [meta_div]
            metas_conv = [meta_conv]
            logger.info(
                f"[baseline] Loaded single agent: {meta_div.name} (div), {meta_conv.name} (conv)"
            )
        return metas_div, metas_conv

    @staticmethod
    async def _broadcast_agents_ready(ws_hub, session_state, agents_div_data, agents_conv_data, message: str = ""):
        """广播 skills_ready 事件并更新 session_state。"""
        session_state["session_agents_div"] = [
            agent_frontend_dict(a) for a in agents_div_data
        ]
        session_state["session_agents_conv"] = [
            agent_frontend_dict(a) for a in agents_conv_data
        ]
        await ws_hub.broadcast({
            "type": "skills_ready",
            "data": {
                "message": message or "技能清单已加载，头脑风暴即将开始",
                "agents_div": session_state["session_agents_div"],
                "agents_conv": session_state["session_agents_conv"],
            },
        })

    @staticmethod
    async def run_diverge(
        session_id: str,
        config: SessionConfig,
        session_state: dict,
        hooks: SessionHooks,
    ):
        """Run the full divergence-then-convergence pipeline."""
        from engine.graph import create_brainstorm_graph
        from engine.state import make_initial_state

        app_config, persist, log_svc, llm, merger, kg, ws_hub = (
            BrainstormRunner._init_services(config.enable_explicit_cache)
        )
        await kg.initialize(config.topic)

        metas_div, metas_conv = BrainstormRunner._load_diverge_agents(config, app_config)

        div_dir = app_config.AGENTS_DIV_BASELINE_DIR if config.baseline_mode else app_config.AGENTS_DIV_DIR
        conv_dir = app_config.AGENTS_CONV_BASELINE_DIR if config.baseline_mode else app_config.AGENTS_CONV_DIR

        agents_div_data = BrainstormRunner._load_filtered_agents(
            metas_div, config.agent_ids_div, div_dir, config.baseline_mode
        )
        agents_conv_data = BrainstormRunner._load_filtered_agents(
            metas_conv, config.agent_ids_conv, conv_dir, config.baseline_mode
        )

        await BrainstormRunner._broadcast_agents_ready(
            ws_hub, session_state, agents_div_data, agents_conv_data
        )

        graph = create_brainstorm_graph(llm, ws_hub, kg, log_svc, persist, merger)
        initial_state = make_initial_state(
            session_id, config.topic, agents_div_data, agents_conv_data, config.model_dump()
        )

        hooks.clear_step_event(session_id)
        BrainstormRunner._init_session_state(session_state, session_id, "divergence")

        await BrainstormRunner._execute_graph(
            session_state, graph, initial_state, ws_hub, hooks, session_id
        )

    @staticmethod
    def _load_conv_agents(config, app_config):
        """加载标准轮 Agent 元数据，处理 Baseline 模式。返回 metas_conv。"""
        from loaders.config_loader import load_all_agents

        metas_conv = load_all_agents(app_config.AGENTS_CONV_DIR)
        if config.baseline_mode:
            from loaders.config_loader import load_baseline_agent
            meta_conv = load_baseline_agent(app_config.AGENTS_CONV_BASELINE_DIR)
            if not meta_conv:
                raise HTTPException(
                    status_code=400,
                    detail="Baseline mode requires agent.json in agents_conv_baseline/",
                )
            metas_conv = [meta_conv]
            logger.info(f"[baseline convergence] Loaded single agent: {meta_conv.name}")
        logger.info(f"[convergence] loaded {len(metas_conv)} agents")
        return metas_conv

    @staticmethod
    async def run_convergence(
        session_id: str,
        config: SessionConfig,
        graph_data: dict,
        sorted_topics: list,
        agent_ids_conv: list = None,
        completed_topics: list = None,
        eval_traversal_order: str = "bottom_up",
        *,
        session_state: dict,
        hooks: SessionHooks,
    ):
        """Run convergence-only phase, loading state from an existing knowledge graph."""
        from engine.graph import create_brainstorm_graph
        from engine.state import make_initial_state

        app_config, persist, log_svc, llm, merger, kg, ws_hub = (
            BrainstormRunner._init_services(config.enable_explicit_cache)
        )

        logger.info(f"[convergence] Task started for session {session_id}")

        if "traversal_order" not in graph_data:
            graph_data["traversal_order"] = eval_traversal_order
            logger.info(f"[convergence] 保存遍历顺序到图谱: {eval_traversal_order}")

        await kg.initialize_from_data(graph_data)

        metas_conv = BrainstormRunner._load_conv_agents(config, app_config)
        conv_dir = app_config.AGENTS_CONV_BASELINE_DIR if config.baseline_mode else app_config.AGENTS_CONV_DIR
        agents_conv_data = BrainstormRunner._load_filtered_agents(
            metas_conv, agent_ids_conv, conv_dir, config.baseline_mode
        )
        logger.info(f"[convergence] agents_conv_data prepared: {len(agents_conv_data)} agents")

        skip_msg = f"（已跳过 {len(completed_topics)} 个已完成论点）" if completed_topics else ""
        message = f"已从知识图谱加载 {len(sorted_topics)} 个论点，直接进入标准轮{skip_msg}"
        await BrainstormRunner._broadcast_agents_ready(
            ws_hub, session_state, [], agents_conv_data, message
        )
        if completed_topics:
            # Add skipped_topics to broadcast data
            pass

        graph = create_brainstorm_graph(llm, ws_hub, kg, log_svc, persist, merger)

        initial_state = make_initial_state(
            session_id, config.topic, [], agents_conv_data, config.model_dump()
        )
        initial_state["phase"] = "convergence"
        initial_state["sorted_topics"] = sorted_topics
        initial_state["knowledge_graph"] = graph_data

        hooks.clear_step_event(session_id)
        BrainstormRunner._init_session_state(
            session_state, session_id, "convergence", sorted_topics=sorted_topics
        )

        logger.info("[convergence] calling ainvoke")
        await BrainstormRunner._execute_graph(
            session_state, graph, initial_state, ws_hub, hooks, session_id
        )

    @staticmethod
    def _launch_background_graph(session_state: dict, graph, initial_state: dict, ws_hub, hooks: SessionHooks, session_id: str):
        """启动后台图执行任务。"""
        async def _run_from_snapshot():
            await BrainstormRunner._execute_graph(
                session_state, graph, initial_state, ws_hub, hooks, session_id
            )

        task = asyncio.create_task(_run_from_snapshot())
        session_state["task"] = task

        def _task_done_cb(t):
            try:
                t.result()
            except asyncio.CancelledError:
                logger.info("resume_from_snapshot task was cancelled")
            except (RuntimeError, KeyError, ValueError, ConnectionError, OSError) as e:
                logger.error(f"resume_from_snapshot task EXCEPTION: {e}")
            except Exception as e:
                logger.error(f"resume_from_snapshot task unexpected EXCEPTION: {e}", exc_info=True)

        task.add_done_callback(_task_done_cb)
        return task

    @staticmethod
    async def resume_and_run(
        session_id: str,
        snapshot_name: str,
        session_state: dict,
        hooks: SessionHooks,
    ) -> dict:
        """Restore state from a snapshot and resume graph execution.

        Returns a result dict suitable for the HTTP response.
        Raises ``FileNotFoundError`` if the snapshot does not exist.
        """
        from config import app_config
        from engine.graph import create_brainstorm_graph
        from engine.state import make_initial_state
        from loaders.config_loader import load_all_agents, load_baseline_agent

        # 1. Load snapshot
        snapshot = await load_snapshot(session_id, snapshot_name)
        state = snapshot["state"]
        graph_data = snapshot["graph"]

        # 2. Extract config and parameters
        config_data = state.get("config", {})
        topic = state.get("topic", config_data.get("topic", "未命名主题"))
        phase = state.get("phase", "divergence")
        mode = state.get("mode", "diverge")
        baseline_mode = config_data.get("baseline_mode", False)

        # 3. Reload agents
        agents_div_data, agents_conv_data = reload_agents_from_snapshot(
            state, baseline_mode, app_config, load_all_agents, load_baseline_agent
        )

        # 4. Build SessionConfig
        session_config = build_session_config_from_snapshot(
            config_data, topic, baseline_mode, mode
        )

        # 5. Initialize services and graph
        _, persist, log_svc, llm, merger, kg, ws_hub = BrainstormRunner._init_services(
            session_config.enable_explicit_cache
        )
        await kg.initialize_from_data(graph_data)
        graph = create_brainstorm_graph(llm, ws_hub, kg, log_svc, persist, merger)

        # 6. Build initial state with overlay
        initial_state = make_initial_state(
            session_id, topic, agents_div_data, agents_conv_data, session_config.model_dump()
        )
        overlay_state_on_initial(initial_state, state, session_id)

        # 7. Clean up and pre-create events
        hooks.clear_step_event(session_id)
        if state.get("waiting_for_confirmation", False):
            hooks.get_confirm_event(session_id)
            logger.info(
                f"[resume_from_snapshot] waiting_for_confirmation=True, "
                f"pre-created confirm_event for {session_id[:8]}"
            )

        # 8. Update session state and populate frontend agents
        restore_session_state(session_state, state, session_id, mode, phase)
        populate_session_agents(session_state, agents_div_data, agents_conv_data)

        # 9. Launch background graph execution
        BrainstormRunner._launch_background_graph(
            session_state, graph, initial_state, ws_hub, hooks, session_id
        )

        logger.info(f"Resumed from snapshot: {session_id[:8]}.../{snapshot_name}, phase={phase}")
        return {
            "status": "ok",
            "message": f"已从快照 {snapshot_name} 恢复执行",
            "session_id": session_id,
            "phase": phase,
        }
