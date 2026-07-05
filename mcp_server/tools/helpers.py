"""Tools 层共享辅助函数"""


def create_llm_service():
    """创建通用 LLM 服务实例（preparation / generators 共用）"""
    from services.llm_service import DashScopeLLMService
    from config import app_config

    return DashScopeLLMService(
        api_key=app_config.DASHSCOPE_API_KEY,
        model=app_config.DASHSCOPE_MODEL,
        timeout=app_config.LLM_TIMEOUT,
    )
