"""Brainstorm session helper functions -- lifecycle and snapshot utilities."""
import logging
from typing import Optional

from models.agent import AgentState
from models.session import SessionConfig

logger = logging.getLogger(__name__)


def reload_agents_from_snapshot(state: dict, baseline_mode: bool, app_config,
                                 load_all_agents, load_baseline_agent):
    """Reload agent data from snapshot state."""
    agents_div_data = state.get("agents_div", [])
    agents_conv_data = state.get("agents_conv", [])

    if not agents_div_data:
        if baseline_mode:
            meta_div = load_baseline_agent(app_config.AGENTS_DIV_BASELINE_DIR)
            agents_div_data = [AgentState.from_meta(meta_div).model_dump()] if meta_div else []
        else:
            metas_div = load_all_agents(app_config.AGENTS_DIV_DIR)
            agents_div_data = [AgentState.from_meta(m).model_dump() for m in metas_div]
    if not agents_conv_data:
        if baseline_mode:
            meta_conv = load_baseline_agent(app_config.AGENTS_CONV_BASELINE_DIR)
            agents_conv_data = [AgentState.from_meta(meta_conv).model_dump()] if meta_conv else []
        else:
            metas_conv = load_all_agents(app_config.AGENTS_CONV_DIR)
            agents_conv_data = [AgentState.from_meta(m).model_dump() for m in metas_conv]

    return agents_div_data, agents_conv_data


async def load_snapshot(session_id: str, snapshot_name: str):
    """Load and validate a snapshot, returning the snapshot dict.

    Raises FileNotFoundError if the snapshot does not exist.
    """
    from services.snapshot_service import SnapshotService
    snapshot_service = SnapshotService()
    snapshot = await snapshot_service.load_snapshot(
        session_id=session_id, snapshot_name=snapshot_name,
    )
    if not snapshot:
        raise FileNotFoundError(
            f"快照不存在: {snapshot_name} (session {session_id})"
        )
    return snapshot


def overlay_state_on_initial(initial_state: dict, saved_state: dict, session_id: str):
    """Overlay saved state values onto the initial state dict."""
    for key, value in saved_state.items():
        if key in initial_state:
            initial_state[key] = value
    initial_state["session_id"] = session_id


def build_session_config_from_snapshot(config_data: dict, topic: str,
                                        baseline_mode: bool, mode: str) -> SessionConfig:
    """Build a SessionConfig from snapshot configuration data."""
    return SessionConfig(
        topic=topic,
        topic_description=config_data.get("topic_description", ""),
        baseline_mode=baseline_mode,
        debug_mode=config_data.get("debug_mode", True),
        enable_diverge_mode=mode == "diverge",
        eval_strategy=config_data.get("eval_strategy", "top_down"),
        max_eval_rounds_per_node=config_data.get("max_eval_rounds_per_node", 5),
        eval_feasibility_threshold=config_data.get("eval_feasibility_threshold", 0.5),
        conv_guidance=config_data.get("conv_guidance", ""),
        enable_explicit_cache=config_data.get("enable_explicit_cache", True),
    )


def restore_session_state(session_state: dict, state: dict, session_id: str,
                           mode: str, phase: str):
    """Restore session state fields from saved state."""
    session_state["session_id"] = session_id
    session_state["status"] = "running"
    session_state["current_round"] = state.get("round", 0)
    session_state["current_mode"] = mode
    session_state["phase"] = phase
    session_state["config"] = state.get("config", {})
    session_state["sorted_topics"] = state.get("sorted_topics", [])
    session_state["current_macro_index"] = state.get("current_macro_index", 0)
    session_state["current_micro_round"] = state.get("current_micro_round", 0)


def agent_frontend_dict(agent_data: dict) -> dict:
    """Extract fields needed by frontend AgentList / AgentConfigView.

    Excludes heavy internal fields (skills_text, personal_content,
    working_memory, personal_cache) that are only used at runtime.
    """
    return {
        "id": agent_data["id"],
        "name": agent_data["name"],
        "personality": agent_data["personality"],
        "avatar_url": agent_data.get("avatar_url", ""),
        "llm_params": agent_data.get("llm_params", {}),
        "skills_manifest": agent_data.get("skills_manifest", ""),
        "eval_dimension_keys": agent_data.get("eval_dimension_keys", []),
        "jump_thinking": agent_data.get("jump_thinking", False),
        "status": "idle",
    }


def populate_session_agents(session_state: dict, agents_div_data, agents_conv_data):
    """Populate frontend agent lists in session state."""
    session_state["session_agents_div"] = [
        agent_frontend_dict(a) for a in agents_div_data
    ]
    session_state["session_agents_conv"] = [
        agent_frontend_dict(a) for a in agents_conv_data
    ]
