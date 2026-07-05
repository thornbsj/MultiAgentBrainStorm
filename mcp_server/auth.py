"""API Key 认证中间件"""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from mcp_server.config import MCP_API_KEY


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not MCP_API_KEY:
            return await call_next(request)

        if request.url.path in ("/health", "/mcp/health"):
            return await call_next(request)

        auth_header = request.headers.get("authorization", "")
        if not auth_header.startswith("Bearer ") or auth_header[7:] != MCP_API_KEY:
            return JSONResponse(
                status_code=401,
                content={"error": "Unauthorized: invalid or missing API key"},
            )

        return await call_next(request)
