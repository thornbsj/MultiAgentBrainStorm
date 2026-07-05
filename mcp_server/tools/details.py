"""辅助 Tool: 获取头脑风暴详细结果"""
import json
import logging
import os

from mcp_server.config import override_data_dir

logger = logging.getLogger(__name__)


async def get_brainstorm_details(session_id: str) -> str:
    """获取指定 Session 的完整详细数据：知识图谱、评分、发言记录、LLM 调用日志。

    Args:
        session_id: brainstorm 返回的 session_id
    """
    override_data_dir()

    from config import app_config

    result = {
        "session_id": session_id,
        "status": "ok",
    }

    graph_path = app_config.KNOWLEDGE_GRAPH_PATH
    if os.path.isfile(graph_path):
        try:
            with open(graph_path, "r", encoding="utf-8") as f:
                result["knowledge_graph"] = json.load(f)
        except Exception as e:
            result["knowledge_graph_error"] = str(e)
    else:
        result["knowledge_graph"] = None

    llm_log_path = app_config.LLM_LOG_PATH
    if os.path.isfile(llm_log_path):
        try:
            records = []
            with open(llm_log_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        records.append(json.loads(line))
            result["llm_call_count"] = len(records)
            result["llm_calls"] = records
        except Exception as e:
            result["llm_calls_error"] = str(e)
    else:
        result["llm_calls"] = []

    action_log_path = app_config.ACTION_LOG_PATH
    if os.path.isfile(action_log_path):
        try:
            records = []
            with open(action_log_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        records.append(json.loads(line))
            result["action_log"] = records
        except Exception as e:
            result["action_log_error"] = str(e)
    else:
        result["action_log"] = []

    return json.dumps(result, ensure_ascii=False, indent=2)
