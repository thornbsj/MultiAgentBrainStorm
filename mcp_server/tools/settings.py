"""设置管理 Tools: 读取和修改 MCP 端配置"""
import json
import logging

from mcp_server.session_manager import (
    get_current_session_id,
    get_mcp_settings,
    reset_mcp_settings,
    update_mcp_settings,
)

logger = logging.getLogger(__name__)


async def get_settings() -> str:
    """获取当前 MCP 端的所有配置项（对应前端悬浮设置窗口中的参数）。

    返回 8 个可配置参数及其当前值：
    - max_div_rounds: 发散轮最大轮次 (1-5)
    - max_raw_ideas: 最大论点数 (1-100)
    - working_memory_window: 记忆窗口 (1-10)
    - conclusion_similarity_threshold: 相似度阈值 (0.0-1.0)
    - diverge_max_original: 发散原创观点数上限 (0-10)
    - diverge_max_derivative: 发散衍生观点数上限 (0-10)
    - deep_cultivate_max_derivative: 深耕衍生观点数上限 (0-10)
    - deep_cultivate_max_original: 深耕原创观点数上限 (0-10)
    """
    settings = get_mcp_settings()
    result = {
        "settings": settings,
        "message": "当前 MCP 配置。可通过 update_settings 修改。",
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


async def update_settings(settings_json: str) -> str:
    """修改 MCP 端的配置项（可一次修改单个或多个）。

    头脑风暴运行中不允许修改，会返回错误。

    Args:
        settings_json: JSON 对象字符串，包含要修改的配置项。
            示例: '{"diverge_max_original": 3, "conclusion_similarity_threshold": 0.9}'

    可修改的配置项：
    - max_div_rounds: 发散轮最大轮次 (整数, 1-5)
    - max_raw_ideas: 最大论点数 (整数, 1-100)
    - working_memory_window: 记忆窗口 (整数, 1-10)
    - conclusion_similarity_threshold: 相似度阈值 (浮点数, 0.0-1.0)
    - diverge_max_original: 发散原创观点数上限 (整数, 0-10)
    - diverge_max_derivative: 发散衍生观点数上限 (整数, 0-10)
    - deep_cultivate_max_derivative: 深耕衍生观点数上限 (整数, 0-10)
    - deep_cultivate_max_original: 深耕原创观点数上限 (整数, 0-10)
    """
    if get_current_session_id() is not None:
        return json.dumps({
            "error": "brainstorm_running",
            "message": "头脑风暴运行中，不允许修改设置。请先调用 stop_session 停止后再修改。",
        }, ensure_ascii=False)

    try:
        updates = json.loads(settings_json)
    except json.JSONDecodeError as e:
        return json.dumps({
            "error": "invalid_json",
            "message": f"settings_json 解析失败: {e}",
        }, ensure_ascii=False)

    if not isinstance(updates, dict):
        return json.dumps({
            "error": "invalid_format",
            "message": "settings_json 必须是 JSON 对象",
        }, ensure_ascii=False)

    errors = update_mcp_settings(updates)
    if errors:
        return json.dumps({
            "error": "validation_failed",
            "errors": errors,
            "message": f"设置项验证失败: {'; '.join(errors)}",
        }, ensure_ascii=False, indent=2)

    current = get_mcp_settings()
    return json.dumps({
        "status": "updated",
        "updated_fields": list(updates.keys()),
        "current_settings": current,
        "message": f"已更新 {len(updates)} 项设置。",
    }, ensure_ascii=False, indent=2)


async def reset_settings() -> str:
    """重置所有配置项为默认值。

    头脑风暴运行中不允许重置。
    """
    if get_current_session_id() is not None:
        return json.dumps({
            "error": "brainstorm_running",
            "message": "头脑风暴运行中，不允许重置设置。请先调用 stop_session 停止后再重置。",
        }, ensure_ascii=False)

    reset_mcp_settings()
    current = get_mcp_settings()
    return json.dumps({
        "status": "reset",
        "current_settings": current,
        "message": "所有设置已重置为默认值。",
    }, ensure_ascii=False, indent=2)
