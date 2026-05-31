"""
多Agent头脑风暴 FastAPI 主应用入口
"""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import json

from config import app_config
from routers.agents import router as agents_router
from routers.config_router import router as config_router
from routers.session import router as session_router
from ws.hub import manager as ws_manager

# ── 日志配置：所有模块输出到控制台 ─────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler()  # 只输出到控制台
    ]
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup logic
    app_config.ensure_dirs()
    logger.info(f"BrainStorm backend started. Project root: {app_config.PROJECT_ROOT}")
    logger.info(f"API Key configured: {'yes' if app_config.DASHSCOPE_API_KEY else 'NO - set DASHSCOPE_API_KEY'}")
    yield
    # Shutdown logic (if any)


app = FastAPI(
    title="多Agent头脑风暴",
    description="基于LangGraph的多Agent回合制头脑风暴系统",
    version="1.0.0",
    lifespan=lifespan,
)

# ── CORS配置（允许前端开发服务器）──────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 静态文件（头像）─────────────────────────────────────────────────────
app_config.ensure_dirs()
app.mount("/static/avatars", StaticFiles(directory=app_config.AVATARS_DIR), name="avatars")

# ── REST路由 ─────────────────────────────────────────────────────────────
app.include_router(agents_router)
app.include_router(session_router)
app.include_router(config_router)


# ── WebSocket路由 ─────────────────────────────────────────────────────────
@app.websocket("/ws/brainstorm")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        # 发送欢迎消息
        await ws_manager.send_to(websocket, {
            "type": "connected",
            "data": {"message": "WebSocket连接成功", "connections": ws_manager.connection_count},
        })
        # 保持连接，处理客户端消息
        while True:
            try:
                data = await websocket.receive_text()
                msg = json.loads(data)
                await _handle_client_message(msg)
            except Exception:
                break
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(websocket)


async def _handle_client_message(msg: dict):
    """处理前端发来的WebSocket控制消息"""
    from routers.session import _pause_event, _session_state
    msg_type = msg.get("type")
    if msg_type == "pause":
        _pause_event.clear()
        _session_state["status"] = "paused"
    elif msg_type == "resume":
        _pause_event.set()
        _session_state["status"] = "running"
    elif msg_type == "reset":
        _pause_event.set()
        _session_state["status"] = "idle"


# ── 健康检查 ─────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}


if __name__ == "__main__":
    import uvicorn
    # 直接运行此文件时启动服务，配置与 launch.json 保持一致
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8001,
        reload=True,
        log_level="info"
    )
