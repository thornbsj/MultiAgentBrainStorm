import os
from dotenv import load_dotenv

load_dotenv(override=True)


class AppConfig:
    """应用全局配置，从环境变量读取敏感信息"""

    # LLM配置（DashScope）
    DASHSCOPE_API_KEY: str = os.getenv("DASHSCOPE_API_KEY", "")
    DASHSCOPE_MODEL: str = os.getenv("DASHSCOPE_MODEL", "qwen-plus")
    DASHSCOPE_EMBEDDING_MODEL: str = os.getenv("DASHSCOPE_EMBEDDING_MODEL", "text-embedding-v2")
    LLM_TIMEOUT: int = int(os.getenv("LLM_TIMEOUT", "60"))

    # CORS 允许的前端源（逗号分隔），默认保留本地开发地址
    ALLOWED_ORIGINS: list = [
        s.strip()
        for s in os.getenv(
            "ALLOWED_ORIGINS",
            "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173",
        ).split(",")
        if s.strip()
    ]

    # 后端监听端口
    BACKEND_PORT: int = int(os.getenv("BACKEND_PORT", "8001"))

    # WebSocket 心跳间隔（秒），防止中间层设备因空闲超时断开连接
    WS_HEARTBEAT_INTERVAL: int = int(os.getenv("WS_HEARTBEAT_INTERVAL", "30"))

    # 父节点向量匹配阈值（当文本匹配失败时，使用向量相似度匹配父节点的最低阈值）
    PARENT_MATCH_THRESHOLD: float = float(os.getenv("PARENT_MATCH_THRESHOLD", "0.7"))

    # 路径配置
    PROJECT_ROOT: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    # Agent配置目录（发散轮和标准轮分开）
    AGENTS_DIV_DIR: str = os.path.join(PROJECT_ROOT, "config", "agents_div")
    AGENTS_CONV_DIR: str = os.path.join(PROJECT_ROOT, "config", "agents_conv")
    # Baseline模式Agent配置目录（单Agent）
    AGENTS_DIV_BASELINE_DIR: str = os.path.join(PROJECT_ROOT, "config", "agents_div_baseline")
    AGENTS_CONV_BASELINE_DIR: str = os.path.join(PROJECT_ROOT, "config", "agents_conv_baseline")
    DATA_DIR: str = os.path.join(PROJECT_ROOT, "data")
    LOGS_DIR: str = os.path.join(PROJECT_ROOT, "data", "logs")
    AVATARS_DIR: str = os.path.join(PROJECT_ROOT, "data", "avatars")

    # 图谱备份目录
    GRAPH_BACKUPS_DIR: str = os.path.join(PROJECT_ROOT, "data", "graph_backups")

    # Agent 配置备份目录（智能生成 Agent 替换前自动备份旧 agents_div / agents_conv）
    AGENT_BACKUPS_DIR: str = os.path.join(PROJECT_ROOT, "data", "agent_backups")

    # 会话快照目录（用于调试模式下的保存/恢复）
    SESSION_SNAPSHOTS_DIR: str = os.path.join(PROJECT_ROOT, "data", "session_snapshots")

    # 节点评估配置
    EVAL_FEASIBILITY_THRESHOLD: float = float(os.getenv("EVAL_FEASIBILITY_THRESHOLD", "0.5"))
    EVAL_STRATEGY: str = os.getenv("EVAL_STRATEGY", "top_down")  # "top_down" | "bottom_up"
    MAX_EVAL_ROUNDS_PER_NODE: int = int(os.getenv("MAX_EVAL_ROUNDS_PER_NODE", "5"))

    # 新标准轮评估阈值配置
    EVAL_T_OVERALL: float = float(os.getenv("EVAL_T_OVERALL", "3.0"))     # 总平均分最低要求

    # Function Calling 工具调用最大连续失败次数
    MAX_TOOL_CALL_RETRIES: int = int(os.getenv("MAX_TOOL_CALL_RETRIES", "3"))

    # 发散轮图谱归纳：顶级节点（topic_root 直接子节点）最大数量
    # 若顶级节点数 ≤ 此值则跳过 LLM 归纳合并，直接以各顶级节点为簇
    MAX_TOP_LEVEL_NODES: int = int(os.getenv("MAX_TOP_LEVEL_NODES", "6"))

    # 启航轮主持人精选：去重后若候选论点超过此值，由主持人精选
    MAX_LAUNCH_NODES: int = int(os.getenv("MAX_LAUNCH_NODES", "6"))

    # ACD（平均链深度）策略切换阈值
    # 当 KG 节点数 >= ACD_NODE_THRESHOLD 且 ACD < ACD_DEPTH_THRESHOLD 时，
    # 切换为"垂直深耕"策略；否则使用"发散"策略
    ACD_NODE_THRESHOLD: int = int(os.getenv("ACD_NODE_THRESHOLD", "10"))
    ACD_DEPTH_THRESHOLD: float = float(os.getenv("ACD_DEPTH_THRESHOLD", "1.5"))

    # 持久化文件路径
    KNOWLEDGE_GRAPH_PATH: str = os.path.join(PROJECT_ROOT, "data", "knowledge_graph.json")
    AGENTS_STATE_PATH: str = os.path.join(PROJECT_ROOT, "data", "agents_state.json")
    SESSION_META_PATH: str = os.path.join(PROJECT_ROOT, "data", "session_meta.json")
    ACTION_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "action_log.jsonl")
    REJECTED_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "rejected_ideas_log.jsonl")
    LLM_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "llm_calls.jsonl")
    TOOL_CALLS_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "tool_calls.jsonl")
    LLM_FILE_LOG_PATH: str = os.path.join(PROJECT_ROOT, "data", "logs", "llm_calls.log")

    @classmethod
    def ensure_dirs(cls) -> None:
        """确保所有必要目录存在"""
        for d in [cls.DATA_DIR, cls.LOGS_DIR, cls.AVATARS_DIR,
                  cls.AGENTS_DIV_DIR, cls.AGENTS_CONV_DIR,
                  cls.AGENTS_DIV_BASELINE_DIR, cls.AGENTS_CONV_BASELINE_DIR,
                  cls.GRAPH_BACKUPS_DIR,
                  cls.AGENT_BACKUPS_DIR, cls.SESSION_SNAPSHOTS_DIR]:
            os.makedirs(d, exist_ok=True)



from prompts import PromptConfig


app_config = AppConfig()
prompt_config = PromptConfig()


def parse_thinking_answer(text: str) -> tuple[str, str]:
    """
    解析包含 <thinking> 和 <answer> 标签的文本。
    
    Returns:
        (thinking_content, answer_content) 元组
        如果没有找到标签，则返回 ("", text)
    """
    import re
    
    thinking = ""
    answer = ""
    
    # 提取 thinking 部分
    thinking_match = re.search(r'<thinking>(.*?)</thinking>', text, re.DOTALL)
    if thinking_match:
        thinking = thinking_match.group(1).strip()
    
    # 提取 answer 部分
    answer_match = re.search(r'<answer>(.*?)</answer>', text, re.DOTALL)
    if answer_match:
        answer = answer_match.group(1).strip()
    
    # 如果没有找到 answer 标签，返回原文本
    if not answer:
        answer = text.strip()
    
    return thinking, answer
