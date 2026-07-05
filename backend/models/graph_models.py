from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field
from datetime import datetime


class RawQuote(BaseModel):
    agent_id: str = ""
    quote: str = ""
    turn_id: str = ""


class HostQuote(BaseModel):
    """主持人截取的与该论点相关的Agent原话片段（区别于raw_quotes中记录的Agent完整输出）"""
    agent_id: str = ""        # 原话来源Agent
    quote: str = ""           # 主持人截取的相关原话
    turn_id: str = ""         # 来源轮次


class GraphNode(BaseModel):
    id: str
    type: Literal["topic", "subtopic", "conclusion"]
    label: str
    description: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    votes: Optional[int] = None
    status: str = "raw"  # "raw" | "active" | "pruned" | "merged"
    content_type: str = "summary"      # "summary"(主持人提炼) 或 "raw"(原始发言)
    parent_ids: List[str] = Field(default_factory=list)   # 父节点ID列表
    children_ids: List[str] = Field(default_factory=list)  # 子节点反向索引
    semantic_hash: str = ""            # 嵌入向量哈希（用于快速去重比对）
    created_by: str = "agent"          # "host" 或 "agent"，标识节点创建者
    raw_quotes: List[RawQuote] = Field(default_factory=list)  # 引用来源列表（Agent完整发言）
    host_quotes: List["HostQuote"] = Field(default_factory=list)  # 主持人截取的相关原话片段
    vote_score: int = 0                # 投票分数（用于排序）
    is_discarded: bool = False         # 节点是否被评估投票舍弃
    duplicate_of: Optional[str] = None  # 与哪个节点重复（去重判定）
    eval_scores: Dict[str, Any] = Field(default_factory=dict)  # 评分结果存储
    original_content: Optional[str] = None  # 可复用性总结前的原始内容
    agent_abstractions: List[Dict[str, Any]] = Field(default_factory=list)  # 各Agent的可复用性提炼
    eval_status: Optional[str] = None  # 评估状态：None(未处理) | "pending"(处理中) | "completed"(已完成)
    eval_completed_at: Optional[str] = None  # 评估完成时间（ISO格式）
    is_representative: bool = False  # 是否为簇内代表性节点（标准轮按簇评估时选出）
    cluster_conclusion: Optional[str] = None  # 复用性合并后的结论（标准轮簇级合并结果）


class GraphEdge(BaseModel):
    source: str
    target: str
    relation: Literal["has_subtopic", "has_conclusion", "derived_from"]


class KnowledgeGraph(BaseModel):
    nodes: List[GraphNode] = Field(default_factory=list)
    edges: List[GraphEdge] = Field(default_factory=list)
    traversal_order: str = "bottom_up"  # 标准轮遍历顺序："bottom_up"(从下往上/叶子到父) | "top_down"(从上往下/父到叶子)
