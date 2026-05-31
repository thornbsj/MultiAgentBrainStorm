from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class EvalDimension(BaseModel):
    """评价维度配置"""
    key: str  # 英文key，如 "novelty"
    label: str  # 中文标签，如 "新颖性"
    description: str  # 1-5分说明
    threshold: float = Field(default=2.0, ge=1.0, le=5.0)  # 该维度最低通过阈值


def _default_eval_dimensions() -> list[EvalDimension]:
    """默认评价维度配置"""
    return [
        EvalDimension(
            key="novelty",
            label="新颖性",
            description="1=毫无新意, 2=略有创新, 3=有一定创新, 4=较为创新, 5=极具突破性",
            threshold=3.0,
        ),
        EvalDimension(
            key="impact",
            label="影响力",
            description="1=影响甚微, 2=影响较小, 3=中等影响, 4=影响较大, 5=影响深远",
            threshold=2.0,
        ),
        EvalDimension(
            key="feasibility",
            label="可行性",
            description="1=几乎不可行, 2=难度极高, 3=有挑战但可行, 4=较易实施, 5=极易实施",
            threshold=2.0,
        ),
        EvalDimension(
            key="reuse",
            label="可复用性",
            description="1=仅限当前场景, 2=复用性很低, 3=可部分复用, 4=可高度复用, 5=通用模式",
            threshold=2.0,
        ),
    ]


class SessionConfig(BaseModel):
    topic: str
    topic_description: str = ""  # 主题详细描述/补充定义/对Agent的额外要求
    warm_start_anchors: str = ""  # 热启动思维锚点：冷启动时作为基准样例（不进入知识图谱）
    conv_guidance: str = ""  # 标准轮大方向指导语（可选），在标准轮开始前输入给 Agent 作为额外指引
    total_rounds: int = Field(default=6, ge=1, le=20)
    diverge_rounds: int = Field(default=2, ge=0, le=5)
    enable_diverge_mode: bool = True
    working_memory_window: int = Field(default=3, ge=1, le=10)
    conclusion_similarity_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    max_div_rounds: int = 3                    # 发散轮最大轮次
    max_raw_ideas: int = 50                    # 发散轮最大论点数
    debug_mode: bool = False                   # 调试模式：启用后每轮结束暂停等待用户点击下一步
    eval_feasibility_threshold: float = Field(default=0.5, ge=0.0, le=1.0)  # 节点评估可行性阈值
    eval_strategy: str = "top_down"            # 节点评估策略: "top_down" | "bottom_up"
    max_eval_rounds_per_node: int = 5          # 每个节点最大评估讨论轮次
    
    # Agent 参与选择（前端勾选框控制）
    agent_ids_div: list[str] = []              # 发散轮参与者 ID 列表（为空则使用目录下所有 Agent）
    agent_ids_conv: list[str] = []             # 标准轮参与者 ID 列表（为空则使用目录下所有 Agent）
    eval_traversal_order: str = "bottom_up"    # 标准轮遍历顺序："bottom_up"(从下往上) | "top_down"(从上往下)

    # 新标准轮评估配置
    eval_dedup_vote_threshold: float = Field(default=0.5, ge=0.0, le=1.0)  # 去重投票阈值
    eval_dimensions: list[EvalDimension] = Field(default_factory=_default_eval_dimensions)  # 评价维度配置
    eval_t_overall: float = Field(default=3.0, ge=1.0, le=5.0)  # 总平均分最低要求


class NodeEvalVote(BaseModel):
    """节点评估投票"""
    agent_id: str
    agent_name: str
    node_id: str
    vote: str  # "feasible" | "not_feasible"
    reason: str = ""
    timestamp: str = ""


class Speech(BaseModel):
    agent_id: str
    agent_name: str
    content: str
    round: int
    timestamp: str


class Thought(BaseModel):
    agent_id: str
    agent_name: str
    content: str
    round: int
    timestamp: str


class ProposedConclusion(BaseModel):
    agent_id: str
    agent_name: str
    text: str
    round: int


class MergedConclusion(BaseModel):
    text: str
    source_agent_ids: List[str]
    original_texts: List[str]
    votes: int = 0


class Vote(BaseModel):
    agent_id: str
    agent_name: str
    conclusion_text: Optional[str] = None  # None表示弃权
    round: int
    timestamp: str


class HostDecision(BaseModel):
    """AI主持人决策"""
    action: str  # "continue" 或 "stop"
    reason: str
    continue_agents: List[str] = []  # 建议下一轮优先发言的Agent ID


class VerdictVote(BaseModel):
    """裁决投票"""
    agent_id: str
    agent_name: str
    topic_id: str
    vote: str  # "adopt", "pending", "reject"
    reason: str = ""
    timestamp: str = ""


class FinalVerdict(BaseModel):
    """最终决议"""
    topic_id: str
    label: str
    status: str  # "adopted", "pending", "rejected"
    support_ratio: float  # 支持率
    votes_detail: Dict[str, int] = {}  # {"adopt": N, "pending": N, "reject": N}
