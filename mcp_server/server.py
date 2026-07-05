"""MCP Server 入口 — Streamable HTTP 传输"""
import logging
import os

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("mcp_server")

from mcp_server.config import MCP_API_KEY, MCP_HOST, MCP_PORT, setup_backend_path

setup_backend_path()

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("AIBrainStorm")

from mcp_server.tools.brainstorm import (
    get_session_progress,
    start_brainstorm,
    stop_session,
)
from mcp_server.tools.analysis import (
    deduplicate_ideas,
    merge_conclusions,
    score_knowledge_graph,
)
from mcp_server.tools.details import get_brainstorm_details
from mcp_server.tools.generators import (
    confirm_agents,
    generate_eval_dimensions,
    generate_topic_description,
    generate_warm_start,
    get_eval_dimensions,
    recommend_agents,
    save_eval_dimensions,
    validate_agents,
)
from mcp_server.tools.preparation import (
    prepare_agents,
    prepare_eval_dimensions,
    prepare_topic,
    prepare_warm_start,
)
from mcp_server.tools.settings import (
    get_settings,
    reset_settings,
    update_settings,
)

mcp.tool()(start_brainstorm)
mcp.tool()(get_session_progress)
mcp.tool()(stop_session)
mcp.tool()(prepare_topic)
mcp.tool()(prepare_eval_dimensions)
mcp.tool()(prepare_agents)
mcp.tool()(prepare_warm_start)
mcp.tool()(generate_topic_description)
mcp.tool()(get_eval_dimensions)
mcp.tool()(save_eval_dimensions)
mcp.tool()(generate_eval_dimensions)
mcp.tool()(recommend_agents)
mcp.tool()(validate_agents)
mcp.tool()(confirm_agents)
mcp.tool()(generate_warm_start)
mcp.tool()(get_brainstorm_details)
mcp.tool()(score_knowledge_graph)
mcp.tool()(deduplicate_ideas)
mcp.tool()(merge_conclusions)
mcp.tool()(get_settings)
mcp.tool()(update_settings)
mcp.tool()(reset_settings)

from mcp_server.resources.data_sources import (
    read_agents_resource,
    read_eval_dimensions_resource,
    read_graph_resource,
)

mcp.resource("brainstorm://agents")(read_agents_resource)
mcp.resource("brainstorm://eval-dimensions")(read_eval_dimensions_resource)
mcp.resource("brainstorm://graph/{session_id}")(read_graph_resource)


def create_app():
    """创建带认证中间件的 Starlette 应用"""
    from starlette.responses import JSONResponse

    from mcp_server.auth import AuthMiddleware

    mcp_app = mcp.streamable_http_app()

    # 兼容 /mcp 与 /mcp/ 两种 URL，禁用 Starlette 默认的 307 重定向
    # （许多 MCP 客户端不会自动跟随 307，或跟随时丢失 POST body/headers）
    mcp_app.router.redirect_slashes = False
    mcp_route = next(
        (r for r in mcp_app.router.routes if getattr(r, "path", None) == "/mcp"),
        None,
    )
    if mcp_route is not None:
        mcp_app.add_route("/mcp/", mcp_route.endpoint)

    async def health(request):
        return JSONResponse({"status": "ok", "service": "AIBrainStorm MCP Server"})

    mcp_app.add_route("/health", health, methods=["GET"])
    mcp_app.add_middleware(AuthMiddleware)

    return mcp_app


def main():
    import uvicorn

    app = create_app()

    logger.info(f"Starting AIBrainStorm MCP Server on {MCP_HOST}:{MCP_PORT}")
    logger.info(f"Auth: {'API Key enabled' if MCP_API_KEY else 'Open (no auth)'}")
    logger.info(f"Data dir: data/mcp/ (isolated from main backend)")

    uvicorn.run(app, host=MCP_HOST, port=MCP_PORT)


if __name__ == "__main__":
    main()
