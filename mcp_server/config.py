"""MCP Server 配置管理"""
import os
import sys


def setup_backend_path():
    """将 backend/ 加入 sys.path，确保可以 import 现有模块"""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    backend_dir = os.path.join(project_root, "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)


setup_backend_path()

MCP_PORT = int(os.environ.get("MCP_PORT", "8081"))
MCP_HOST = os.environ.get("MCP_HOST", "0.0.0.0")
MCP_API_KEY = os.environ.get("MCP_API_KEY", "")

HARD_LIMIT_MAX_DIV_ROUNDS = 5
HARD_LIMIT_MAX_RAW_IDEAS = 100
DEFAULT_MAX_DIV_ROUNDS = 2
DEFAULT_MAX_RAW_IDEAS = 20


def override_data_dir():
    """将 app_config 数据路径重定向到 data/mcp/，实现与后端的数据隔离"""
    from config import app_config

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    mcp_data_dir = os.path.join(project_root, "data", "mcp")

    app_config.DATA_DIR = mcp_data_dir
    app_config.LOGS_DIR = os.path.join(mcp_data_dir, "logs")
    app_config.SESSION_SNAPSHOTS_DIR = os.path.join(mcp_data_dir, "session_snapshots")
    app_config.KNOWLEDGE_GRAPH_PATH = os.path.join(mcp_data_dir, "knowledge_graph.json")
    app_config.AGENTS_STATE_PATH = os.path.join(mcp_data_dir, "agents_state.json")
    app_config.SESSION_META_PATH = os.path.join(mcp_data_dir, "session_meta.json")
    app_config.ACTION_LOG_PATH = os.path.join(mcp_data_dir, "logs", "action_log.jsonl")
    app_config.REJECTED_LOG_PATH = os.path.join(mcp_data_dir, "logs", "rejected_ideas_log.jsonl")
    app_config.LLM_LOG_PATH = os.path.join(mcp_data_dir, "logs", "llm_calls.jsonl")
    app_config.TOOL_CALLS_LOG_PATH = os.path.join(mcp_data_dir, "logs", "tool_calls.jsonl")

    os.makedirs(mcp_data_dir, exist_ok=True)
    os.makedirs(app_config.LOGS_DIR, exist_ok=True)
    os.makedirs(app_config.SESSION_SNAPSHOTS_DIR, exist_ok=True)
