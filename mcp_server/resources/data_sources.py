"""MCP Resources: 只读数据源暴露"""
import json
import logging
import os

from mcp_server.config import override_data_dir

logger = logging.getLogger(__name__)


async def read_agents_resource() -> str:
    """brainstorm://agents - 返回所有可用 Agent 列表及配置"""
    from loaders.config_loader import load_all_agents
    from config import app_config

    result = {"divergence_agents": [], "convergence_agents": []}

    try:
        metas_div = load_all_agents(app_config.AGENTS_DIV_DIR)
        result["divergence_agents"] = [
            {
                "id": m.id,
                "name": m.name,
                "personality": m.personality,
                "avatar_url": m.avatar_url,
                "llm_params": m.llm_params.model_dump() if hasattr(m.llm_params, "model_dump") else {},
                "eval_dimension_keys": m.eval_dimension_keys,
                "jump_thinking": m.jump_thinking,
            }
            for m in metas_div
        ]
    except Exception as e:
        logger.warning(f"[mcp] failed to load divergence agents: {e}")

    try:
        metas_conv = load_all_agents(app_config.AGENTS_CONV_DIR)
        result["convergence_agents"] = [
            {
                "id": m.id,
                "name": m.name,
                "personality": m.personality,
                "avatar_url": m.avatar_url,
                "llm_params": m.llm_params.model_dump() if hasattr(m.llm_params, "model_dump") else {},
                "eval_dimension_keys": m.eval_dimension_keys,
                "jump_thinking": m.jump_thinking,
            }
            for m in metas_conv
        ]
    except Exception as e:
        logger.warning(f"[mcp] failed to load convergence agents: {e}")

    return json.dumps(result, ensure_ascii=False, indent=2)


async def read_eval_dimensions_resource() -> str:
    """brainstorm://eval-dimensions - 返回当前评估维度定义"""
    from config import app_config

    dim_path = os.path.join(app_config.DATA_DIR, "eval_dimensions.json")
    if not os.path.isfile(dim_path):
        dim_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", "eval_dimensions.json",
        )

    if os.path.isfile(dim_path):
        try:
            with open(dim_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            return json.dumps({"error": str(e)}, ensure_ascii=False)

    from models.session import _default_eval_dimensions
    defaults = _default_eval_dimensions()
    return json.dumps(
        [d.model_dump() if hasattr(d, "model_dump") else d for d in defaults],
        ensure_ascii=False, indent=2,
    )


async def read_graph_resource(session_id: str) -> str:
    """brainstorm://graph/{session_id} - 返回指定 Session 的知识图谱"""
    override_data_dir()
    from config import app_config

    graph_path = app_config.KNOWLEDGE_GRAPH_PATH
    if os.path.isfile(graph_path):
        try:
            with open(graph_path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            return json.dumps({"error": str(e)}, ensure_ascii=False)

    return json.dumps({"error": f"未找到知识图谱文件 (session: {session_id})"}, ensure_ascii=False)
